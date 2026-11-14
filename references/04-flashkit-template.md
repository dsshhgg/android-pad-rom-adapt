# 04 · 做一个能发出去的一键刷机包

目标：别人拿到压缩包，双击一个 bat 就能刷完，出错能自己看懂，失败了能回滚。

---

## 1. 目录结构（照这个来）

```
<机型>_<ROM>_FlashKit\
├─ 刷机事项.md              ← 必读：前提、流程、回滚、已知现象、校验值
├─ 00_校验镜像.bat          ← 只校验不刷
├─ 01_一键刷入.bat          ← 主流程
├─ 02_进入9008.bat          ← adb → EDL
├─ 03_9008刷入.bat          ← EDL 救砖（写物理分区）
├─ 04_状态校验.bat          ← 刷完看状态
├─ images\                  ← 要刷的镜像 + SHA256SUMS.txt
├─ rollback\                ← 回滚套件 + SHA256SUMS.txt
├─ tools\                   ← adb.exe / fastboot.exe / AdbWinApi.dll / AdbWinUsbApi.dll
├─ edl\                     ← fh_loader.exe / QSaharaServer.exe / prog_firehose*.elf / rawprogram*.xml
└─ scripts\                 ← *.ps1 具体逻辑（bat 只做启动器）
```

要点：

- **bat 只当启动器**，逻辑全放 PowerShell —— bat 的好用写法太受限，且中文在 bat 里是编码雷区。
- **自带 adb/fastboot**，不要让用户装 SDK。
- **回滚套件必须一起给**，否则出问题无法复位。

---

## 2. 编码与路径三坑（都实测踩过）

| 坑 | 现象 | 解法 |
|---|---|---|
| `.bat` 里写中文 | 乱码 / 命令被截断 | **bat 内容纯 ASCII**；中文放到 ps1 里输出 |
| `.ps1` 存成 UTF-8 **无 BOM** | PS 5.1 按 ANSI 解析，中文变乱码或报错 | 存 **UTF-8 with BOM** |
| `.ps1` 用 `throw` 报错 | 用户看到一大坨红色堆栈 | 自定义 `Die()`：打印一句红字 + `exit 1` |

生成 BOM 的正确写法：

```powershell
$txt = [System.IO.File]::ReadAllText($p, [System.Text.Encoding]::UTF8)
[System.IO.File]::WriteAllText($p, $txt, (New-Object System.Text.UTF8Encoding($true)))
```

bat 启动器模板（ASCII，注意 `%~dp0` 带反斜杠）：

```bat
@echo off
chcp 936 >nul
setlocal
cd /d "%~dp0"
title <Device> Flash ROM - by <author>
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\flash.ps1"
echo.
pause
```

---

## 3. 主流程脚本骨架（状态机是核心）

刷机包最脆弱的地方是"用户当前处于什么状态"。必须四种都覆盖：

```powershell
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$adb  = Join-Path $root 'tools\adb.exe'
$fb   = Join-Path $root 'tools\fastboot.exe'
$img  = Join-Path $root 'images'

function Die($m){ Write-Host $m -ForegroundColor Red; exit 1 }

# ---- 1. 文件齐不齐 ----
foreach($p in @(@{n='product';f='product.img'},@{n='system';f='system.img'},
                @{n='system_ext';f='system_ext.img'},@{n='vbmeta_system';f='vbmeta_system.img'})){
  if(-not (Test-Path (Join-Path $img $p.f))) { Die "缺少镜像: $($p.f)" }
}

# ---- 2. 判断设备状态 ----
$state = 'none'
for($i=0;$i -lt 60;$i++){
  if(((& $adb devices) -join "`n") -match '\s+device(\s|$)') { $state='adb'; break }
  if(((& $fb  devices) -join "`n") -match 'fastboot')        { $state='fastboot'; break }
  Start-Sleep 3
}
if($state -eq 'none'){ Die '没检测到设备（开 adb / 进 bootloader / 或去跑 9008 脚本）' }

# ---- 3. 进 fastbootd（逻辑分区只能在这里刷）----
if($state -eq 'adb'){ & $adb reboot fastboot | Out-Null; Start-Sleep 6 }
$ok=$false
for($i=0;$i -lt 60;$i++){
  if((( & $fb devices) -join "`n") -match 'fastboot'){
    if(((& $fb getvar is-userspace) -join "`n") -match 'yes'){ $ok=$true; break }
    & $fb reboot fastboot | Out-Null; Start-Sleep 8        # 从 bootloader 转到 fastbootd
  }
  Start-Sleep 3
}
if(-not $ok){ Die '进不了 fastbootd' }

# ---- 4. 机型防呆（防止刷错设备）----
$prod = ((& $fb getvar product) -join "`n")
if($prod -notmatch '<device>|<codename>'){
  $c = Read-Host 'product 不匹配，确认继续输入 YES'
  if($c -ne 'YES'){ Die '用户取消' }
}

# ---- 5. 逐个刷，失败即停 ----
foreach($p in $parts){
  $out = ((& $fb flash $p.n (Join-Path $img $p.f)) 2>&1) -join "`n"
  Add-Content $log $out
  if($out -notmatch 'Finished\.' -or $out -match 'FAILED'){ Die "$($p.n) 刷写失败" }
}

# ---- 6. 重启并等真的起来 ----
& $fb reboot | Out-Null
$booted=$false
$deadline=(Get-Date).AddMinutes(6)
while((Get-Date) -lt $deadline){
  if(((& $adb devices) -join "`n") -match '\s+device(\s|$)'){
    if(((& $adb shell getprop sys.boot_completed) -join '').Trim() -eq '1'){ $booted=$true; break }
  }
  Start-Sleep 5
}
```

设计要点：

1. **`fastboot getvar is-userspace`** 判断是否真在 fastbootd —— 否则会报 `unknown partition`。
2. **机型校验**必须有，刷错机型的代价是变砖。
3. 每步失败 **立即停**，不要把 4 个镜像刷一半。
4. 等 `sys.boot_completed=1` 而不是等固定秒数。
5. 全程写日志文件（`flash_log.txt`），并在文档里告诉用户"出问题发这两个文件"。
6. 刷后可选的机型参数（density/方向/隐藏错误弹窗）用 `Read-Host` 询问，默认不写，别擅自改用户设置。

---

## 4. 校验清单交付物

`images\SHA256SUMS.txt`（两空格分隔，`Get-FileHash` 的输出格式即可）：

```
f46c5580e647d6a4f44d972a9db9e3b1be1b1b93ae132f357a3476eda9dab996  product.img
e92fa9c1a090c583e83634a5deb16664873ab268f09cf4fd657cc642015dad45  system.img
```

校验脚本按行解析时注意：**文件名可能含空格**，取 `$parts[-1]` 而不是 `$parts[1]`。

---

## 5. 压缩与发布

```powershell
# 必须在"包的上一级目录"执行，并传相对路径，否则 zip 内会多出盘符路径层级
cd E:\release
& "C:\Program Files\7-Zip\7z.exe" a -tzip -mx5 -mmt=on "KitName_by_author.zip" "KitName"
```

踩过的坑：

| 坑 | 现象 | 解法 |
|---|---|---|
| 传绝对路径 | 解压后多出 `rom\release\KitName\...` 层级 | 用相对路径 + 在上一级目录执行 |
| 只改了文档就想打新包 | 全量重压 10 分钟 | `7z u` 增量更新（只重压改动文件，几秒） |
| 中文文件名 | 有的工具解压乱码 | 7-Zip 默认写 UTF-8 标志；用 .NET `ZipFile` 枚举条目名验证一遍 |
| 没验包 | 别人解压报错才发现 | 发布前必跑 `7z t`（要看到 `Everything is Ok`） |

发布信息建议写进文档首部：

```
作者 / Author：<name>   ·  <主页>
本包由 <name> 制作，转载或二次分发请保留署名。
```

---

## 6. 文档必须写到的 8 件事

1. 适用机型 + BL 状态 + 只刷哪个槽
2. 文件清单（每个镜像对应哪个分区、多大）
3. 前提（开发者选项 / USB 调试授权）
4. 主流程分步（每步脚本会做什么）
5. **为什么镜像要和 vbmeta 同批刷**（否则用户会自己拆开刷）
6. 9008 的能力边界（能写什么、不能写什么）
7. 回滚步骤（成对刷 + 命令原文）
8. 已知现象表（哪些"看着像 bug 其实正常"，例如平板的左右双面板、开机一次性错误弹窗）
