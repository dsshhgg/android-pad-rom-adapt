# 02 · 镜像手术：debugfs 注入 + SELinux 标签 + AVB 重签

适用：**BL 已解锁**，但**没有 root**，需要改 `system` / `system_ext` / `product` 这类只读分区里的文件（追加 / 替换 / 删除一个文件、替换一个 jar、改一个配置）。

不适用：需要在设备上实时改（那要 root）；改 vendor/odm 且其哈希在顶层 `vbmeta` 里（步骤相同，但重签对象不同，风险更高）。

---

## 0. 先理解你能改的是哪一层

解锁机上的启动校验链大致是：

```
ABL  →  vbmeta_a (顶层，根信任，常为原厂签名)
          ├─ chain: vbmeta_system_a（公钥指针，不含哈希）
          │     ├─ hashtree descriptor: system      (Root Digest + salt)
          │     ├─ hashtree descriptor: system_ext
          │     └─ hashtree descriptor: product
          └─ hashtree descriptor: boot / vendor_boot / ...
```

要点：

- 顶层 `vbmeta` 里只有指向 `vbmeta_system` 的**公钥**（chain descriptor），**不含其哈希**。所以只要你能用**那把公钥对应的私钥**签 `vbmeta_system`，改 `system/system_ext/product` 就不需要动顶层 vbmeta。`【实机】` AOSP `testkey` 场景下这是成立的（很多移植 ROM 正是这么做的）。
- 每个被改的分区都要重算 **hashtree 并回写 footer**，然后用新的 Root Digest 重新生成 `vbmeta_system`。
- **镜像与 vbmeta 必须成对刷**。

---

## 1. 动手前：可复现校验（强烈建议，能救命）

目的：证明你对"当前已刷入的那套东西"用的参数完全正确。做法是把当前镜像重新签一遍，和**当前已刷入的那份 vbmeta 文件**做 sha256 比对。

```bash
# 用"当前正在用的"镜像重建 vbmeta_system，与"当前正在用的"vbmeta_system 文件比对
python3 avbtool.py make_vbmeta_image --flags 0 \
  --include_descriptors_from_image sysF.img \
  --include_descriptors_from_image sysextH.img \
  --include_descriptors_from_image prodF.img \
  --algorithm SHA256_RSA2048 --key testkey_rsa2048.pem \
  --padding_size 4096 --rollback_index 0 --output /tmp/vbs_check.img

sha256sum /tmp/vbs_check.img  vbmeta_system_flashed.img
```

`【实机】` 一致时的输出（这就是"参数确认无误"的证据）：

```
0e54efebbe6513952a4fc258dfe54394408b97d7883c6d401fbfcebb75b18018  /tmp/vbs_check.img
0e54efebbe6513952a4fc258dfe54394408b97d7883c6d401fbfcebb75b18018  vbmeta_system_flashed.img
```

**不一致时不要继续**：avbtool 输出是确定性的（无时间戳），不一致只可能是下列之一 ——

| 差异来源 | 检查点 |
|---|---|
| 描述符**顺序**不同 | `--include_descriptors_from_image` 的顺序要与原来一致 |
| `--flags` 不同 | 0 / 2 / 3 |
| `--padding_size` 不同 | 常见 4096；有的机型 0 |
| `--rollback_index` 不同 | 常为 0 |
| 用的 key 不同 | 比对 `info_image` 里的公钥 |
| 镜像本身不是当初那份 | 比 `Root Digest` |

`avbtool info_image --image X | grep -E "Flags|Rollback Index|Algorithms|Public key"` 可以逐项核对。

---

## 2. 提取"干净"的数据镜像

带 AVB footer 的镜像文件 = `数据内容 + 哈希树 + vbmeta_blob`，总长等于 `partition_size`。要改内容必须先把数据段单独切出来。

```bash
# data_size 从 partition_size 减去 footer，或直接沿用你当初构建时用的数据长度
head -c 2909995008 part.img > part_data.img

# 校验：数据长度应是 4096 的整数倍（UFS 常见 4K 扇区）
python3 -c "print(2909995008/4096)"     # 应为整数
```

`partition_size` 的获取途径（按可靠性排序）：

1. 你自己的构建脚本里写死的值（最可靠）
2. `avbtool info_image --image part.img | grep 'Image size'`
3. 设备端 `adb shell blockdev --getsize64 /dev/block/by-name/product`

---

## 3. 用 debugfs 改内容

`debugfs` 直接操作 ext4 镜像文件，不需要 mount（WSL/容器里权限最省事）。

```bash
# 看目录
debugfs -R 'ls -l /etc/device_features' part_data.img

# 取出一个文件
debugfs -R 'cat /etc/foo.conf' part_data.img > foo.conf

# 替换：必须先 rm 再 write（直接 write 同名会报 File exists）
debugfs -w -R 'rm /etc/foo.conf' part_data.img
debugfs -w -R 'write /root/foo.conf /etc/foo.conf' part_data.img

# 新增
debugfs -w -R 'write /root/new.conf /etc/new.conf' part_data.img
```

注意：

- `write` 的**源路径是宿主机路径**，**目标路径是镜像内路径**。
- 写入后文件属主/权限默认 root:root 0644，一般够用；需要可执行要另外 `sif`。
- 有些环境里 `debugfs -w` 会提示 `Filesystem modified`，属正常。

### 3.1 关键一步：补 SELinux 标签

`debugfs write` **不会**带 `security.selinux` xattr。文件在系统里就是 `unlabeled`，被 SELinux 策略拒绝。

```bash
debugfs -w -R 'ea_set /etc/foo.conf security.selinux u:object_r:system_file:s0' part_data.img

# 验证（必须看到这一行）
debugfs -R 'ea_list /etc/foo.conf' part_data.img
#   Extended attributes:
#   security.selinux (25) = "u:object_r:system_file:s0"

# 对照：同目录里原本就有的文件应该长这样（长度多 1，末尾带 \000）
debugfs -R 'ea_list /etc/foo_original.conf' part_data.img
#   security.selinux (26) = "u:object_r:system_file:s0\000"
```

**标签取什么值**：抄同目录/同类型原有文件的上下文，别自己编。

| 分区内路径 | 常见上下文 |
|---|---|
| `/system/etc/**`、`/system/framework/**` | `u:object_r:system_file:s0` |
| `/system_ext/etc/**`、`/system_ext/framework/**` | `u:object_r:system_file:s0`（同 system） |
| `/product/etc/**` | `u:object_r:system_file:s0` |
| `/vendor/etc/**` | `u:object_r:vendor_configs_file:s0` |
| `/data/local/tmp/**`（临时脚本） | `u:object_r:shell_data_file:s0` |

> `ea_set` 写入的值没有尾部 `\000`（长度少 1），`【实机】` 内核接受，行为正常；若你的环境里仍被判 `unlabeled`，改用无 `ea_set` 能力的工具（如 `setfattr` after mount）或先 mount 再 `chcon`。

### 3.2 修文件系统

```bash
e2fsck -fy part_data.img        # 有输出是正常的，修完再往下
```

### 3.3 "unlabeled" 的症状目录（遇到了先想这一条）

| 症状 | 为什么 |
|---|---|
| `ls -l` 显示 `-?????????  ? ?    ?` | stat 被拒（连元数据都读不到，不一定是权限位问题） |
| `logcat -b events \| grep avc` 里 `tcontext=u:object_r:unlabeled:s0` | 直接证据 |
| Java 侧 `NoClassDefFoundError`（明明 jar/dex 在） | 类加载器读不到 → 整个 library 列表被丢弃 |
| 某配置读到默认值 / 走 `catch` 兜底（日志里 `get X from Parser exception`） | 读取抛异常 → 回落到 false/默认 |
| 行为"改了但没用"，但文件内容确认已改 | 同上：进程读不到新文件 |

---

## 4. 重算 AVB

### 4.1 给分区加 hashtree footer

```bash
python3 avbtool.py add_hashtree_footer \
  --image part_data.img \
  --partition_size 2999996416 \
  --partition_name product \
  --hash_algorithm sha256 \
  --salt 0000000000000000000000000000000000000000000000000000000000000001 \
  --do_not_generate_fec \
  --algorithm SHA256_RSA4096 \
  --key testkey_rsa4096.pem
```

参数说明：

| 参数 | 说明 |
|---|---|
| `--partition_size` | 必须是**分区真实大小**；镜像会被补零/加尾到该长度 |
| `--partition_name` | 必须与分区名一致（`vbmeta` 里的描述符靠它匹配） |
| `--salt` | 与原构建一致；不确定时看 `info_image` 里旧的 Salt |
| `--do_not_generate_fec` | 不做 FEC；有 FEC 的机型要改成生成 FEC 并给 `--fec_num_roots` |
| `--algorithm/--key` | 分区级签名算法与私钥；GKI 机型常用 `SHA256_RSA4096` |
| 输出 | 原地修改 `part_data.img`，长度变成 `partition_size` |

校验：

```bash
python3 avbtool.py info_image --image part_data.img | grep -E "Image size|Root Digest"
```

### 4.2 重建 vbmeta

```bash
python3 avbtool.py make_vbmeta_image --flags 0 \
  --include_descriptors_from_image sysF.img \
  --include_descriptors_from_image sysextH.img \
  --include_descriptors_from_image prodP.img \
  --algorithm SHA256_RSA2048 --key testkey_rsa2048.pem \
  --padding_size 4096 --rollback_index 0 \
  --output vbmeta_system_new.img
```

| 参数 | 说明 |
|---|---|
| `--flags` | 0 = 不校验 hashtree 内容（仍校验签名）；常见原厂值可从旧 vbmeta 的 `info_image` 读 |
| `--include_descriptors_from_image` × N | **顺序要与原来一致**，且必须包含**所有**由该 vbmeta 管辖的分区 |
| `--padding_size` | 若分区是 4096 字节，这里 4096 正好填满；有的用 0 |
| `--algorithm/--key` | 必须是顶层 vbmeta 里 chain descriptor 指向的**那把公钥的私钥** |

校验（三行 Root Digest 必须与 4.1 输出、以及未改分区保持一致）：

```bash
python3 avbtool.py info_image --image vbmeta_system_new.img | grep -E "Partition Name|Root Digest"
```

---

## 5. 刷入

```bash
adb reboot fastboot                 # 进 fastbootd
fastboot devices                    # 必须能看到 <serial> fastboot
fastboot getvar is-userspace        # 应为 yes（= 在 fastbootd，而不是 bootloader）

fastboot flash product       product.img
fastboot flash system        system.img
fastboot flash system_ext    system_ext.img
fastboot flash vbmeta_system vbmeta_system_new.img

fastboot reboot
```

要点：

- **逻辑分区只能在 fastbootd 刷**（`is-userspace=yes`）；在 bootloader 里刷会报 `unknown partition` 或失败。
- 大镜像会自动切 sparse（`Sending sparse 'product_a' 1/11`），属正常。
- **镜像与 vbmeta 同一批刷完再重启**，中间不要开机。
- 只刷 A 槽时无需指定 `--slot`（默认当前活动槽）；要明确也可以 `fastboot --slot a flash ...`。
- 回滚同样成对：`fastboot flash product product_prev.img; fastboot flash vbmeta_system vbmeta_system_prev.img`。

---

## 6. 完整时序（照抄即可）

```
【准备】确认 BL 解锁；备份当前镜像 + vbmeta + 记录 sha256
【校验】用当前镜像重建 vbmeta，与已刷入文件 sha256 比对 → 必须一致
【提取】head -c <data_size> part.img > part_data.img
【修改】debugfs -w rm/write
【标签】debugfs -w ea_set <file> security.selinux <用同目录原有文件的上下文>
【校验】debugfs -R ea_list 必须看到 security.selinux
【修复】e2fsck -fy
【签名】avbtool add_hashtree_footer（分区级） → info_image 看 Root Digest
【重建】avbtool make_vbmeta_image（含全部兄弟分区，顺序不变） → info_image 核对
【刷入】adb reboot fastboot → fastboot flash <分区>... → fastboot flash vbmeta_system → fastboot reboot
【验收】adb shell getprop sys.boot_completed；logcat -b events | grep avc 无新增拒绝；功能实测
```

---

## 7. 常见失败与归因

| 现象 | 原因 | 处理 |
|---|---|---|
| 刷完起不来 / 卡开机 | vbmeta 与镜像不配套（漏刷、描述符顺序、flags 不一致） | 重刷成对回滚版；再逐项核对 |
| 起不来且 fastboot 也进不去 | 校验链断在更底层 | 走 9008（见 `03-flash-and-unbrick.md`） |
| 功能缺失但开机正常 | SELinux 标签缺失 / 类加载失败 | `logcat -b events \| grep avc`；补 `ea_set` |
| `avbtool add_hashtree_footer` 报 image too large | 数据段长度 > `partition_size` | 检查 `head -c` 的长度是否取错 |
| `make_vbmeta_image` 生成的字节与原文件不一致 | 参数不同 | 见 §1 的差异表 |
| `debugfs write` 报 `File exists` | 没先 `rm` | 先 `rm` 再 `write` |
