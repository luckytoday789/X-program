#!/usr/bin/env bash
# Isolated PXR launch for the Highbay bundle. Keep the vendor data read-only by convention.
set -eu
base="$HOME/xpro"
export XPRO_TEST_POOL="$base/Highbay_Live_EGO_MPC_2026-11-25/OceanSim-Highbay"
export XPRO_MODE=load
usage() {
  printf '%s\n' '用法：~/xpro/pool.sh [manual | original | plus | work | edit | choose | 泳池目录或入口文件路径]' \
  '  manual           启动空白 Isaac Sim，打开 OceanSim 面板，手动选择并 LOAD' \
  '  original（默认） 使用交付包泳池，自动加载 BlueROV' \
  '  plus             使用 Highbay+ 预览增强版，初始静水' \
  '  work             使用 ~/xpro/pools/work 运行 OceanSim' \
  '  edit             直接编辑工作副本的 Platform.final.usd，不加载 ROV' \
  '  choose           选择其他符合 Highbay 结构的入口文件'
}
if (( $# > 1 )); then usage >&2; exit 2; fi
case "${1:-original}" in
  -h|--help) usage; exit 0 ;;
  manual) export XPRO_MODE=manual ;;
  original) scene="$XPRO_TEST_POOL/data/Platform_new/Platform.final.usd" ;;
  plus) scene="$base/pools/highbay-plus/Platform.final.usd" ;;
  work|edit) scene="$base/pools/work/Platform.final.usd"
    if [[ $1 == edit ]]; then export XPRO_MODE=edit; fi ;;
  choose)
    scene=$(zenity --file-selection --title="选择泳池 USD 入口" --filename="$base/pools/work/" --file-filter='泳池入口 | Platform.final.usd Platform_black_water.usda') || exit 0 ;;
  *) scene=$1; if [[ -d "$scene" ]]; then scene="$scene/Platform.final.usd"; fi ;;
esac
if [[ $XPRO_MODE == manual ]]; then
  unset XPRO_SCENE
  printf '%s\n' 'Isaac Sim · PXR · OceanSim 手动加载模式'
else
  if [[ ! -r "$scene" || ! -f "$scene" ]]; then printf '找不到泳池入口 %s\n' "$scene" >&2; exit 2; fi
  case "${scene##*/}" in
    Platform.final.usd|Platform_black_water.usda) ;;
    *) echo '请选 Platform.final.usd 或 Platform_black_water.usda，扩展按文件名读取水域。' >&2; exit 2 ;;
  esac
  export XPRO_SCENE
  XPRO_SCENE=$(realpath -e -- "$scene")
  if [[ $XPRO_MODE == edit && "$XPRO_SCENE" != "$base/pools/work/Platform.final.usd" ]]; then
    echo '编辑模式只允许打开独立工作副本。' >&2; exit 2
  fi
  printf 'Highbay · PXR · %s\n%s\n' "$XPRO_MODE" "$XPRO_SCENE"
fi
cd "$base"
notice() {
  printf '%s\n' "$1" >&2
  notify-send -a 'Isaac Sim · OceanSim' -t 4500 'Isaac Sim · PXR' "$1" 2>/dev/null || true
}
# Only the waiting shell holds the lock. Kit's background services must not inherit it.
exec 9>>"$base/.pool.lock"
if ! flock -n 9; then
  notice '已经在启动或运行，请切换到现有窗口。'
  exit 0
fi
notice '正在启动，请稍候。窗口就绪后会自动最大化。'
export PATH="$PWD/.isaac50/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1
export __NV_PRIME_RENDER_OFFLOAD=1 __VK_LAYER_NV_optimus=NVIDIA_only
export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nvidia_icd.json
"$PWD/.isaac50/bin/isaacsim" --ext-path "$XPRO_TEST_POOL" --/isaac/startup/ros_bridge_extension= \
 --exec "$PWD/pool_pxr.py" --enable omni.hydra.pxr \
 --/renderer/enabled=pxr --/renderer/active=pxr --/rtx/hydra/mdlMaterialWarmup=false \
 --/app/window/width=1180 --/app/window/height=760 \
 --/app/renderer/resolution/width=1280 --/app/renderer/resolution/height=720 \
 --/plugins/carb.tasking.plugin/threadCount=4 --/app/runLoops/main/rateLimitEnabled=true \
 --/app/runLoops/main/rateLimitFrequency=30 --/app/asyncRendering=false --/renderer/asyncRendering=false 9>&- || {
  rc=$?
  notice "仿真异常退出（$rc），请在终端运行 ~/xpro/pool.sh manual 查看原因。"
  exit "$rc"
}
