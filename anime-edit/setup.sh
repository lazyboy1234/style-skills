#!/usr/bin/env bash
# setup.sh - install the anime-edit skill's tools. Idempotent, no sudo, no shell rc edits.
#
#   bash setup.sh                         # core: ffmpeg check, uv (user-local), Python caches, fonts
#   bash setup.sh --extras matte,beats    # plus chosen extras
#   bash setup.sh --extras all            # everything (about 2.5 GB of downloads; sizes printed first)
#   then: python3 scripts/doctor.py       # smoke-test what works and see the fallbacks
#
# Extras (models go to ~/.cache/anime-edit/ unless a tool keeps its own cache):
#   matte    isnet-anime.onnx (176 MB, Apache-2.0; reuses ~/.u2net/isnet-anime.onnx by symlink)
#   eyes     dghs-imgutils anime face/eye detectors (MIT code; small ONNX files from HF on first use)
#   beats    beat_this final0 checkpoint (MIT, ~80 MB) + torch
#   ocr      rapidocr-onnxruntime (Apache-2.0, ~15 MB)
#   rife     rife-ncnn-vulkan TNTwise build 20250112 (MIT, ~830 MB zip with every model; macOS uses
#            MoltenVK). Set ANIME_EDIT_RIFE=/path/to/rife-ncnn-vulkan to link an existing copy.
#   depth    Depth Anything V2 Small (Apache-2.0, ~100 MB). Never Base/Large (CC BY-NC).
#   gl       moderngl + gl-transitions repo clone (MIT per shader file)
#   upscale  realesrgan-ncnn-vulkan 20220424 (BSD-3, ~50 MB, realesr-animevideov3 models)
#   sam2     SAM 2.1 (Apache-2.0) package + hiera-small checkpoint (~185 MB)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CACHE="${ANIME_EDIT_CACHE:-$HOME/.cache/anime-edit}"
EXTRAS=""
while [ $# -gt 0 ]; do
  case "$1" in
    --extras) EXTRAS="$2"; shift 2;;
    --extras=*) EXTRAS="${1#*=}"; shift;;
    -h|--help) sed -n '2,22p' "$0"; exit 0;;
    *) echo "unknown arg $1"; exit 2;;
  esac
done
[ "$EXTRAS" = "all" ] && EXTRAS="matte,eyes,beats,ocr,rife,depth,gl,upscale,sam2"
mkdir -p "$CACHE/models"
OS="$(uname -s)"; case "$OS" in Darwin) PLAT=macos;; Linux) PLAT=ubuntu;; *) PLAT=windows;; esac
say() { printf '\033[1m==> %s\033[0m\n' "$*"; }
fetch() {  # url dest  (prints size first, skips when present)
  local url="$1" dest="$2"
  if [ -s "$dest" ]; then echo "    have $(basename "$dest")"; return; fi
  local sz; sz=$(curl -sIL "$url" | awk 'tolower($1)=="content-length:"{v=$2} END{printf "%.0f", v/1048576}')
  echo "    downloading $(basename "$dest") (${sz} MB)"
  curl -fsSL --retry 3 -o "$dest.part" "$url" && mv "$dest.part" "$dest"
}

# ---------------- core ----------------
say "core"
if ! command -v ffmpeg >/dev/null; then
  echo "ffmpeg missing: install it (macOS: brew install ffmpeg; Linux: apt install ffmpeg) and rerun"; exit 1
fi
FILTERS="$(ffmpeg -hide_banner -filters 2>/dev/null || true)"
for f in drawtext minterpolate zscale libplacebo; do
  if grep -q " $f " <<<"$FILTERS"; then echo "    ffmpeg filter $f: yes"; else echo "    ffmpeg filter $f: no (not required)"; fi
done
if ! command -v uv >/dev/null && [ ! -x "$HOME/.local/bin/uv" ]; then
  say "installing uv (user-local, ~/.local/bin)"
  curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh
fi
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
"$UV" run -q --no-project --with numpy --with opencv-python-headless --with pillow --with librosa --with soundfile --with scipy \
  python -c "import numpy, cv2, PIL, librosa, soundfile, scipy; print('    python core ok, opencv', cv2.__version__)"
NF=$(ls "$ROOT/assets/fonts" 2>/dev/null | grep -Eic '\.(ttf|otf)$' || true)
echo "    fonts in assets/fonts: $NF"

warm() { "$UV" run -q --no-project "$@"; }
IFS=',' read -r -a LIST <<<"$EXTRAS"
for x in ${LIST[@]+"${LIST[@]}"}; do
  [ -z "$x" ] && continue
  say "extra: $x"
  case "$x" in
    matte)
      if [ -s "$HOME/.u2net/isnet-anime.onnx" ] && [ ! -e "$CACHE/models/isnet-anime.onnx" ]; then
        ln -s "$HOME/.u2net/isnet-anime.onnx" "$CACHE/models/isnet-anime.onnx"; echo "    linked ~/.u2net/isnet-anime.onnx"
      fi
      fetch https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-anime.onnx "$CACHE/models/isnet-anime.onnx"
      warm --with onnxruntime --with numpy python -c "import onnxruntime; print('    onnxruntime', onnxruntime.__version__)";;
    eyes)
      warm --with dghs-imgutils --with onnxruntime --with pillow python -c "
from PIL import Image; from imgutils.detect import detect_faces, detect_eyes
im=Image.new('RGB',(128,128)); detect_faces(im); detect_eyes(im); print('    imgutils models cached')";;
    beats)
      warm --python 3.12 --with numpy --with soundfile --with soxr --with einops --with rotary-embedding-torch --with torch --with torchaudio \
        --with "beat_this @ git+https://github.com/CPJKU/beat_this" python -c "
from beat_this.inference import File2Beats; File2Beats(checkpoint_path='final0', device='cpu'); print('    beat_this final0 cached')";;
    ocr)
      warm --python 3.12 --with rapidocr-onnxruntime --with numpy python -c "from rapidocr_onnxruntime import RapidOCR; RapidOCR(); print('    rapidocr ready')";;
    rife)
      mkdir -p "$CACHE/rife"
      if [ -x "$CACHE/rife/rife-ncnn-vulkan" ]; then echo "    have rife-ncnn-vulkan"
      elif [ -n "${ANIME_EDIT_RIFE:-}" ] && [ -x "$ANIME_EDIT_RIFE" ]; then
        D="$(cd "$(dirname "$ANIME_EDIT_RIFE")" && pwd)"; rmdir "$CACHE/rife" 2>/dev/null || true
        ln -sfn "$D" "$CACHE/rife"; echo "    linked $D"
      elif [ -x "$ROOT/work/toolkit/bin/rife-dl/$PLAT/rife-ncnn-vulkan" ]; then
        rmdir "$CACHE/rife" 2>/dev/null || true; ln -sfn "$ROOT/work/toolkit/bin/rife-dl/$PLAT" "$CACHE/rife"; echo "    linked repo dev copy"
      else
        fetch "https://github.com/TNTwise/rife-ncnn-vulkan/releases/download/20250112/$PLAT.zip" "$CACHE/rife-$PLAT.zip"
        unzip -q -o "$CACHE/rife-$PLAT.zip" -d "$CACHE/rife-unzip" && rmdir "$CACHE/rife" 2>/dev/null || true
        ln -sfn "$CACHE/rife-unzip/$PLAT" "$CACHE/rife"; chmod +x "$CACHE/rife/rife-ncnn-vulkan"; rm -f "$CACHE/rife-$PLAT.zip"
      fi
      [ "$PLAT" = macos ] && xattr -dr com.apple.quarantine "$CACHE/rife/" 2>/dev/null || true
      echo "    rife: $CACHE/rife/rife-ncnn-vulkan";;
    depth)
      warm --python 3.12 --with torch --with transformers --with pillow python -c "
from transformers import pipeline; pipeline('depth-estimation', model='depth-anything/Depth-Anything-V2-Small-hf'); print('    DA-V2-Small cached')";;
    gl)
      warm --with moderngl --with numpy python -c "import moderngl; print('    moderngl', moderngl.__version__)"
      if [ -d "$CACHE/gl-transitions/.git" ]; then git -C "$CACHE/gl-transitions" pull -q --ff-only || true
      else git clone -q --depth 1 https://github.com/gl-transitions/gl-transitions "$CACHE/gl-transitions"; fi
      echo "    $(ls "$CACHE/gl-transitions/transitions" | grep -c glsl) transition shaders";;
    upscale)
      if [ ! -x "$CACHE/realesrgan/realesrgan-ncnn-vulkan" ]; then
        fetch "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-$PLAT.zip" "$CACHE/realesrgan.zip"
        mkdir -p "$CACHE/realesrgan" && unzip -q -o "$CACHE/realesrgan.zip" -d "$CACHE/realesrgan" && rm -f "$CACHE/realesrgan.zip"
        chmod +x "$CACHE/realesrgan/realesrgan-ncnn-vulkan"
        [ "$PLAT" = macos ] && xattr -dr com.apple.quarantine "$CACHE/realesrgan" 2>/dev/null || true
      fi
      echo "    realesrgan: $CACHE/realesrgan/realesrgan-ncnn-vulkan";;
    sam2)
      fetch https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_small.pt "$CACHE/models/sam2.1_hiera_small.pt"
      SAM2_BUILD_CUDA=0 warm --python 3.11 --with torch --with numpy --with "sam-2 @ git+https://github.com/facebookresearch/sam2" \
        python -c "import sam2; print('    sam2 package ok')";;
    *) echo "    unknown extra $x (choose matte,eyes,beats,ocr,rife,depth,gl,upscale,sam2,all)";;
  esac
done
say "done. Next: python3 scripts/doctor.py"
