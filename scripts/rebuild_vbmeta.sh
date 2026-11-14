#!/bin/sh
# rebuild_vbmeta.sh
# 由若干"已带 AVB hashtree footer"的分区镜像重建一个 vbmeta 镜像；
# 可选与"当前已刷入的那份 vbmeta"逐字节比对（可复现校验）。
#
# 用法:
#   ./rebuild_vbmeta.sh --out <new_vbmeta.img> --key <key.pem> [选项] <img1> [img2 ...]
#
# 选项:
#   --out <path>        输出路径（必填）
#   --key <path>        签名私钥（必填，必须是顶层 vbmeta 里 chain 指向的公钥的私钥）
#   --compare <path>    与这份 vbmeta 做 sha256 比对，一致则打印 REPRO OK
#   --flags <N>         默认 0
#   --padding <N>       默认 4096
#   --rollback <N>      默认 0
#   --algorithm <NAME>  默认 SHA256_RSA2048
#   --avbtool "<cmd>"   默认 "python3 avbtool.py"
#
# 例（可复现校验）:
#   ./rebuild_vbmeta.sh --out /tmp/vbs.img --key testkey_rsa2048.pem \
#       --compare vbmeta_system_flashed.img sysF.img sysextH.img prodF.img
#
# 例（改完镜像后重建）:
#   ./rebuild_vbmeta.sh --out vbmeta_system_new.img --key testkey_rsa2048.pem \
#       sysF.img sysextH.img prodP.img
set -e

OUT=""; KEY=""; COMPARE=""; FLAGS=0; PAD=4096; RB=0; ALG="SHA256_RSA2048"; AVB="python3 avbtool.py"
IMGS=""

while [ $# -gt 0 ]; do
  case "$1" in
    --out)       OUT=$2; shift 2 ;;
    --key)       KEY=$2; shift 2 ;;
    --compare)   COMPARE=$2; shift 2 ;;
    --flags)     FLAGS=$2; shift 2 ;;
    --padding)   PAD=$2; shift 2 ;;
    --rollback)  RB=$2; shift 2 ;;
    --algorithm) ALG=$2; shift 2 ;;
    --avbtool)   AVB=$2; shift 2 ;;
    -h|--help)   sed -n '2,30p' "$0"; exit 0 ;;
    -*)          echo "未知选项: $1" >&2; exit 1 ;;
    *)           IMGS="$IMGS $1"; shift ;;
  esac
done

[ -n "$OUT" ] || { echo "缺少 --out" >&2; exit 1; }
[ -n "$KEY" ] || { echo "缺少 --key" >&2; exit 1; }
[ -f "$KEY" ] || { echo "私钥不存在: $KEY" >&2; exit 1; }
[ -n "$IMGS" ] || { echo "没有给任何分区镜像" >&2; exit 1; }

ARGS=""
for i in $IMGS; do
  [ -f "$i" ] || { echo "镜像不存在: $i" >&2; exit 1; }
  ARGS="$ARGS --include_descriptors_from_image $i"
done

echo "== 输入镜像（顺序即描述符顺序，必须与原构建一致）:"
for i in $IMGS; do echo "   $i"; done
echo "== flags=$FLAGS padding=$PAD rollback_index=$RB algorithm=$ALG"

# shellcheck disable=SC2086
$AVB make_vbmeta_image \
  --flags "$FLAGS" \
  $ARGS \
  --algorithm "$ALG" \
  --key "$KEY" \
  --padding_size "$PAD" \
  --rollback_index "$RB" \
  --output "$OUT"

echo
echo "== 新 vbmeta 的描述符:"
$AVB info_image --image "$OUT" | grep -E "Algorithm|Flags|Rollback Index|Partition Name|Root Digest" | head -20

echo
echo "== sha256:"
sha256sum "$OUT"

if [ -n "$COMPARE" ]; then
  if [ ! -f "$COMPARE" ]; then echo "比对目标不存在: $COMPARE" >&2; exit 1; fi
  A=$(sha256sum "$OUT" | cut -d' ' -f1)
  B=$(sha256sum "$COMPARE" | cut -d' ' -f1)
  echo
  if [ "$A" = "$B" ]; then
    echo "✅ REPRO OK  重建结果与 $COMPARE 逐字节一致 —— 参数/顺序/flags 全部正确，可以开始改镜像。"
  else
    echo "❌ REPRO FAIL"
    echo "   重建: $A"
    echo "   对照: $B"
    cat >&2 <<'EOF'
   逐项排查（avbtool 输出是确定性的，不一致必是参数差异）:
     1) --include_descriptors_from_image 的顺序是否与原来一致
     2) --flags（0 / 2 / 3）
     3) --padding_size（4096 / 0）
     4) --rollback_index
     5) 算法/私钥（info_image 里比对公钥字节）
     6) 输入镜像本身是否是当初那份（比对各自 Root Digest）
EOF
    exit 4
  fi
fi
