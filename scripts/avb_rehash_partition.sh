#!/bin/sh
# avb_rehash_partition.sh
# 给一个"纯数据段"的分区镜像加 AVB hashtree footer，并打印 Root Digest。
#
# 用法:
#   ./avb_rehash_partition.sh <data_img> <partition_name> <partition_size> <key.pem> [salt] [algorithm] [avbtool]
#
# 例:
#   ./avb_rehash_partition.sh part_data.img product 2999996416 testkey_rsa4096.pem
#   ./avb_rehash_partition.sh part_data.img product 2999996416 key.pem \
#       0000000000000000000000000000000000000000000000000000000000000001 SHA256_RSA4096
#
# 说明:
#   - <data_img> 会被**原地修改**：变成 <partition_size> 长度（尾部补零 + hashtree + vbmeta blobs）
#   - salt 默认沿用 AOSP 惯例（全零 + 末位 1）
#   - 不做 FEC（--do_not_generate_fec）；需要 FEC 的机型请自行加 --fec_num_roots
#   - avbtool 默认取同目录/上级目录的 avbtool.py，也可用第 7 个参数或 $AVBTOOL 指定
set -e

IMG=${1:?用法: $0 <data_img> <partition_name> <partition_size> <key.pem> [salt] [algorithm] [avbtool]}
NAME=${2:?缺少 partition_name}
SIZE=${3:?缺少 partition_size}
KEY=${4:?缺少 key.pem}
SALT=${5:-0000000000000000000000000000000000000000000000000000000000000001}
ALG=${6:-SHA256_RSA4096}
AVB=${7:-${AVBTOOL:-python3 avbtool.py}}

[ -f "$IMG" ] || { echo "镜像不存在: $IMG" >&2; exit 1; }
[ -f "$KEY" ] || { echo "私钥不存在: $KEY" >&2; exit 1; }

CUR=$(wc -c < "$IMG")
echo "== 输入: $IMG  ($CUR 字节)"
echo "== 分区: $NAME  目标大小: $SIZE"
echo "== 算法: $ALG  salt: $SALT"

if [ "$CUR" -gt "$SIZE" ]; then
  echo "❌ 数据段($CUR) 大于分区大小($SIZE)，参数搞错了？" >&2
  exit 2
fi
if [ $((CUR % 4096)) -ne 0 ]; then
  echo "⚠ 数据长度不是 4096 的整数倍，可能不是纯数据段（是否忘了 head -c 裁 footer？）" >&2
fi

# 已有 footer 时先提示（add_hashtree_footer 会在旧 footer 之后再加一层，务必避免）
if tail -c 64 "$IMG" | head -c 4 | grep -q 'AVBf' 2>/dev/null; then
  echo "❌ 镜像尾部已经存在 AVB footer，不能直接再加。请先裁出纯数据段。" >&2
  exit 3
fi

$AVB add_hashtree_footer \
  --image "$IMG" \
  --partition_size "$SIZE" \
  --partition_name "$NAME" \
  --hash_algorithm sha256 \
  --salt "$SALT" \
  --do_not_generate_fec \
  --algorithm "$ALG" \
  --key "$KEY"

echo
echo "== 结果"
$AVB info_image --image "$IMG" | grep -E "Image size|Algorithm|Root Digest|Salt|Partition Name" | head -12
echo
echo "✅ 完成。把上面的 Root Digest 记下来，重建 vbmeta 后要核对一致。"
