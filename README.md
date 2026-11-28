# android-pad-rom-uefi

> 合并自两份 skill：
> - `android-pad-rom-adapt`（作者 / Author：**dsshhgg** · https://github.com/dsshhgg）——平板 ROM / Recovery 适配方法论（本包 **A 线**）
> - `lenovo-tb331fc-uefi-skill`——Lenovo Xiaoxin Pad 2024 (`TB331FC`) 实机验证过的 Mu-Silicium UEFI bringup（本包 **B 线**）

一个入口同时管两件事：**把别人的手机/平板 ROM 移植过来之后怎么改对**，以及**在同一台实机上把
Mu-Silicium UEFI 引导跑起来**。两条线共用一个纪律层（验收分层、证据等级、刷写与回滚门禁），
所以合并后不会再出现"改镜像时一套规矩、刷 UEFI 时另一套规矩"。

## 这个 skill 解决什么问题

A 线（`01`–`06`、`troubleshooting.md`）：

1. **"还是手机布局"** —— 多数人去改 `device_features` 的 `is_pad` 或狂调 density，其实形态开关在
   `ro.build.characteristics`；而"控制中心是窄条 / 通知在左边"本身就是澎湃平板的正确设计。
2. **density 设多少** —— 给了一条不依赖源机参数的公式：`短边像素 × 160 / 600`。
3. **没有 root 怎么改系统分区** —— debugfs 注入 + 补 `security.selinux` 标签 + 重算 AVB +
   fastbootd 刷入的完整闭环，外带"注入的文件为什么读不到"的症状目录。
4. **改了怕刷坏** —— 动手前先做可复现校验：用当前镜像重建 vbmeta，与已刷入那份比 sha256，
   逐字节一致才继续。
5. **9008 和 fastbootd 到底谁刷什么** —— 逻辑分区只有 fastbootd 能写；9008 只能按物理扇区写，
   落点从官方 `rawprogram*.xml` 里读，别猜。

B 线（`07`–`08`、`Boot-Manager.patch`、`scripts/tb331fc_uefi_tool.py`）：

6. **从原厂 `xbl.elf` 里把 41 个 DXE + 4 个 RawFile 抠出来** —— 连 `.inf` 一起封装，自动补
   `EnvDxe.efi` 与 `ClockDxe.efi` 两个必须打的内存/时钟补丁。
7. **UEFI 镜像怎么打包才能被这台机器的 ABL 接受** —— 未压缩 GKI v4、`text_offset=0x0`、
   `flags=0xa`、`ramdisk_size=0`；`verify-v4` 上机前先离线判一遍。
8. **六个实机坑** —— 卡 Logo、`EnvDxe` ASSERT、白屏、菜单文字不可见、`ConnectAll` 卡死、
   电源键无反应，每个都带反汇编偏移与已验证修复。

## 目录

```text
SKILL.md                                   合并主入口：验收分层、刷写门禁、症状路由、B 线完整流程
README.md                                  本文件
references/
  01-formfactor.md                         A：平板形态判定（源码级依据）、density/dp 公式、横竖屏
  02-image-surgery-avb.md                  A：debugfs 注入 + SELinux 标签 + AVB 重签 + 可复现校验
  03-flash-and-unbrick.md                  A：fastbootd vs 9008、物理分区落点、fh_loader、救砖
  04-flashkit-template.md                  A：一键刷机包目录、编码三坑、脚本骨架、发布与文档清单
  05-agent-playbook-and-v4-recovery.md     A：GKI v4、原厂控制组、板级预算、压缩链与触控事件
  06-evidence-cases.md                     A：UEFI 分层证明表 + 小米互联取证（含 TB331FC 样本）
  07-tb331fc-hardware-memory-map.md        B：平台常量、DDR 内存表、UFS LUN 布局
  08-tb331fc-six-pitfalls-and-fixes.md     B：6 个实机坑的症状、根因（反汇编偏移）与修复
  Boot-Manager.patch                       B：电源键 `0x0102` → 确认键的补丁
  troubleshooting.md                       A：症状 → 层级 → 处置 表（含两个日志假阳性）
scripts/
  inject_file_with_selinux.sh              A：往 ext4 镜像写文件并补 SELinux 标签
  avb_rehash_partition.sh                  A：给分区镜像加 hashtree footer，打印 Root Digest
  rebuild_vbmeta.sh                        A：重建 vbmeta；带 --compare 即可复现校验
  tb331fc_uefi_tool.py                     B：extract-xbl / apply-quirks / pack-v4 / verify-v4
```

## 合并时做了什么

- 两个 `SKILL.md` 合成一份主入口：共用纪律（验收四层、证据四级、单写入会话、`OKAY` ≠ 内容正确）
  只写一遍，A/B 线分别路由到对应参考。
- 编号不冲突：A 线保持 `01`–`06` + `troubleshooting.md` 原编号原文件名（内部互链不用改）；
  B 线两份参考改名为 `07-tb331fc-hardware-memory-map.md`、`08-tb331fc-six-pitfalls-and-fixes.md`，
  并补上彼此与 `06` 的交叉链接。
- `Boot-Manager.patch` 保留原名原路径（`references/Boot-Manager.patch`），因为 `SKILL.md` 的
  `apply-quirks --patch` 示例和 `08` 都直接引用这个路径。
- B 线正文保留英文原文（偏移量、寄存器值、断言语义逐字保留），不做翻译改写。

## 装法

DSH：把整个目录放进 `~/.dsh/skills/`（或你配置的 skills 目录）：

```bash
cp -r android-pad-rom-uefi ~/.dsh/skills/
```

Claude Code / Antigravity / Codex / Gemini CLI：`SKILL.md` 的 YAML frontmatter（`name` /
`description`）是通用格式，直接把目录丢进对应的 skills 目录即可，例如
`~/.claude/skills/android-pad-rom-uefi/`、`~/.gemini/config/skills/android-pad-rom-uefi/`、
`~/.agents/skills/android-pad-rom-uefi/`。

装好之后直接说：

> "用 `android-pad-rom-uefi` 帮我给这个移植包做平板形态适配 / 离线改 `system` 分区"
> "用 `android-pad-rom-uefi` 帮我为 TB331FC 编译 UEFI 并打 `boot_b.img`"

## 依赖

A 线（离线改镜像，不需要 root、不需要 mount）：

- `debugfs`、`e2fsck`（e2fsprogs）
- `python3` + `avbtool`（AOSP `external/avb/avbtool.py`），默认按 `python3 avbtool.py` 调用，
  可用 `--avbtool` / `$AVBTOOL` 覆盖

B 线（编译 UEFI，Linux / WSL2 Ubuntu 24.04）：

- `clang`、`lld`、`mono-devel`、`nasm`、`uuid-dev`、`gcc-aarch64-linux-gnu`、`python3-venv`
- `uefi-firmware-parser`（`extract-xbl --parser` 可指定路径）
- Mu-Silicium 源码树（`build_uefi.py`、`Binaries/tb331fc`）

## 证据标注约定

`【实机】`真实跑过有输出 · `【源码】`反编译/反汇编看到的确切实现 · `【推断】`由前两者推出但未单独
验证 · `【未证】`没证据。复现不了的结论请自行降级为 `【推断】`，不要当定论用。

## 版本

- v2.0 · 2026-11-28 · 合并 `android-pad-rom-adapt` v1.2 与 `lenovo-tb331fc-uefi-skill`：统一主入口
  与刷写门禁，B 线参考改为 `07`/`08` 并补交叉链接，脚本合入同一 `scripts/`。
- A 线历史：v1.2 · 2026-11-26 重写主入口与回滚门禁，区分 Recovery 单项/总量预算，纠正压缩格式与
  UEFI 槽位计数的过度推断，新增触控与互联取证流程 · v1.1 · 2026-11-25 补充 AI 执行协议、工具箱、
  GKI v4 / Recovery / ELF / VINTF / 外设排障手册 · v1.0 · 2026-11-14 初版
- B 线历史：TB331FC 硬件验证版（`1200×2000` 屏、41 DXE、`HideUfsLun4()`、六坑修复、
  v4 打包工具链）

## 许可

内容可自由取用、修改、再发布，**保留署名**即可（A 线署名 `dsshhgg`，见 `LICENSE`）。
