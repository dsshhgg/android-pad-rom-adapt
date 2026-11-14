#!/bin/sh
# inject_file_with_selinux.sh
# 用 debugfs 往 ext4 镜像里写入/替换一个文件，并补上 SELinux 标签、修 fs。
#
# 用法:
#   ./inject_file_with_selinux.sh <img> <host_file> <path_in_image> [context]
#
# 参数:
#   <img>            数据镜像（必须是"去掉 AVB footer 的纯数据段"ext4；本脚本会检测）
#   <host_file>      宿主机上的源文件
#   <path_in_image>  镜像内的目标路径，例如 /etc/foo.conf
#   [context]        SELinux 上下文，默认 u:object_r:system_file:s0
#
# 例:
#   head -c 2909995008 part.img > part_data.img
#   ./inject_file_with_selinux.sh part_data.img ./foo.conf /etc/foo.conf
#   ./avb_rehash_partition.sh part_data.img product 2999996416 testkey_rsa4096.pem
set -e

IMG=${1:?用法: $0 <img> <host_file> <path_in_image> [context]}
SRC=${2:?缺少 host_file}
DST=${3:?缺少 path_in_image}
CTX=${4:-u:object_r:system_file:s0}

[ -f "$IMG" ] || { echo "镜像不存在: $IMG" >&2; exit 1; }
[ -f "$SRC" ] || { echo "源文件不存在: $SRC" >&2; exit 1; }

for t in debugfs e2fsck; do
  command -v "$t" >/dev/null 2>&1 || { echo "缺少工具: $t" >&2; exit 1; }
done

# 1) 如果镜像带 AVB footer，avbtool 能读出信息 —— 提醒先裁掉数据段
if command -v python3 >/dev/null 2>&1; then
  if python3 - "$IMG" <<'PY' 2>/dev/null
import sys, struct
p = sys.argv[1]
with open(p, 'rb') as f:
    f.seek(-64, 2)
    tail = f.read(64)
sys.exit(0 if tail[:4] == b'AVBf' else 1)
PY
  then
    echo "⚠ 该镜像尾部有 AVB footer（AVBf）。请先用 head -c <data_size> 裁出纯数据段再修改。" >&2
    echo "  例: head -c 2909995008 \"$IMG\" > data.img && $0 data.img ..." >&2
    exit 2
  fi
fi

echo "== 目标: $DST"
echo "== 上下文: $CTX"

# 2) 替换（先 rm，否则 write 会报 File exists）
if debugfs -R "stat $DST" "$IMG" 2>/dev/null | grep -q '^Inode:'; then
  echo "== 已存在，先删除"
  debugfs -w -R "rm $DST" "$IMG" >/dev/null 2>&1 || true
fi

echo "== 写入"
debugfs -w -R "write $SRC $DST" "$IMG" 2>&1 | tail -2

# 3) 补 SELinux 标签（关键步骤）
echo "== 设置 security.selinux"
debugfs -w -R "ea_set $DST security.selinux $CTX" "$IMG" 2>&1 | tail -2

# 4) 验证标签
echo "== 验证 xattr"
EA=$(debugfs -R "ea_list $DST" "$IMG" 2>/dev/null || true)
echo "$EA"
if ! echo "$EA" | grep -q 'security.selinux'; then
  echo "❌ 标签没写上。别刷这个镜像 —— 运行时会因 unlabeled 被拒。" >&2
  exit 3
fi

# 5) 修文件系统
echo "== e2fsck"
e2fsck -fy "$IMG" >/dev/null 2>&1 || true

echo
echo "✅ 完成: $DST 已写入并带标签"
echo "   下一步: ./avb_rehash_partition.sh \"$IMG\" <partition_name> <partition_size> <key.pem>"
