# android-pad-rom-adapt

> **作者 / Author：dsshhgg** · https://github.com/dsshhgg
> 把手机/平板的 HyperOS(澎湃)、MIUI、ColorOS 类 ROM 移植到别的平板之后，做「形态适配 + 镜像手术 + 刷机兜底」的方法论 skill。

## 这个 skill 解决什么问题

移植包能开机了，但接下来这几类问题几乎每个人都会遇到，而且**极容易诊断错**：

1. **"还是手机布局"** —— 大多数人都去改 `device_features` 的 `is_pad` 或狂调 density，其实形态开关在 `ro.build.characteristics`，而"控制中心是窄条 / 通知在左边"本身就是澎湃平板的正确设计。
2. **density 该设多少** —— 给了一条不依赖源机参数的公式：`短边像素 × 160 / 600`。
3. **没有 root 怎么改系统分区** —— debugfs 注入 + 补 `security.selinux` 标签 + 重算 AVB + fastbootd 刷入的完整闭环，外带"注入的文件为什么读不到"的症状目录（`unlabeled` 那一类玄学）。
4. **改了怕刷坏** —— 动手前先做「可复现校验」：用当前镜像重建 vbmeta，与已刷入那份比 sha256，逐字节一致才继续。
5. **9008 和 fastbootd 到底谁刷什么** —— 逻辑分区只有 fastbootd 能写；9008 只能按物理扇区写，物理分区落点从官方 `rawprogram*.xml` 里读，别猜。

## 目录

```
SKILL.md                         主入口：判据表、决策、禁止清单、纪律
references/
  01-formfactor.md               平板形态判定（源码级依据）、density/dp 公式、桌面为何不跟随、横竖屏
  02-image-surgery-avb.md        debugfs 注入 + SELinux 标签 + AVB 重签 + 可复现校验 + 刷入时序
  03-flash-and-unbrick.md        fastbootd vs 9008、物理分区落点、fh_loader 流程、Sahara 坑、救砖决策树
  04-flashkit-template.md        做一键刷机包：目录、编码三坑、脚本骨架、打包发布、文档清单
  05-agent-playbook-and-v4-recovery.md  GKI v4、原厂控制组、板级预算、压缩链与触控事件
  06-evidence-cases.md             UEFI 启动标记、槽位计数与小米互联故障的证据边界
  troubleshooting.md             症状 → 层级 → 处置 表（含两个日志假阳性）
scripts/
  inject_file_with_selinux.sh    往 ext4 镜像写文件并补 SELinux 标签（带 AVB footer 检测）
  avb_rehash_partition.sh        给分区镜像加 hashtree footer，打印 Root Digest
  rebuild_vbmeta.sh              重建 vbmeta；带 --compare 即"可复现校验"
```

## 装法

DSH：把整个目录放进 `~/.dsh/skills/`（或你配置的 skills 目录）：

```bash
cp -r android-pad-rom-adapt ~/.dsh/skills/
```

Claude/其他 agent：`SKILL.md` 的 YAML frontmatter（`name` / `description`）是通用格式，直接把目录丢进对应的 skills 目录即可。

## 脚本依赖

- `debugfs`、`e2fsck`（e2fsprogs）
- `python3` + `avbtool`（AOSP `external/avb/avbtool.py`），默认按 `python3 avbtool.py` 调用，可用 `--avbtool` / `$AVBTOOL` 覆盖
- 不需要 root、不需要 mount（全部离线操作镜像文件）

## 证据标注约定

文中用四种标记：`【实机】` 真实跑过有输出 · `【源码】` 反编译/反汇编看到的确切实现 · `【推断】` 由前两者推出未单独验证 · `【未证】` 没证据。

复现不了的结论请自行降级为 `【推断】`，不要当定论用。

## 版本

- v1.2 · 2026-11-26 · 重写主入口与回滚门禁；区分 Recovery 单项/总量预算，纠正压缩格式和 UEFI 槽位计数的过度推断，新增触控与互联取证流程。
- v1.1 · 2026-11-25 · 补充 AI 模型执行协议（五层漏斗、活体热修、预检门禁）、常用工具箱，以及 GKI v4 / Recovery 双 ramdisk / ELF / VINTF / 外设排障手册
- v1.0 · 2026-11-14 · 初版

## 许可

内容可自由取用、修改、再发布，**保留署名**即可。
