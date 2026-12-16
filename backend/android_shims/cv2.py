"""formcut's stand-in for OpenCV on Android, where Chaquopy has no OpenCV build for Python 3.13 (C5, W7).

formcut_android.py puts this folder first on sys.path on Android only; the desktop never sees it. It answers the
OpenCV calls formcut's renderer, effects, grade, masks and frames make, in numpy and Pillow, with OpenCV's argument
order, dtypes and BGR channel order. A call it does not carry raises cv2.error saying so, which the routes turn into
"not available on Android"; tracking, stabilising and face finding need OpenCV routines that are not ported.
"""

from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

__version__ = "formcut-android-stand-in"


class error(Exception):  # noqa: N801 - OpenCV's own name
    pass


INTER_NEAREST, INTER_LINEAR, INTER_CUBIC, INTER_AREA, INTER_LANCZOS4 = 0, 1, 2, 3, 4
WARP_INVERSE_MAP = 16
BORDER_CONSTANT, BORDER_REPLICATE, BORDER_REFLECT, BORDER_REFLECT_101, BORDER_DEFAULT = 0, 1, 2, 4, 4
CV_8U, CV_32F, CV_64F = 0, 5, 6
COLOR_BGR2RGB = COLOR_RGB2BGR = 4
COLOR_BGR2GRAY, COLOR_RGB2GRAY, COLOR_GRAY2BGR, COLOR_GRAY2RGB = 6, 7, 8, 8
COLOR_BGRA2RGBA = COLOR_RGBA2BGRA = 5
COLOR_BGR2RGBA = COLOR_RGB2BGRA = 2
COLOR_RGBA2BGR = COLOR_BGRA2RGB = 3
COLOR_BGRA2BGR, COLOR_RGBA2RGB, COLOR_BGR2BGRA, COLOR_RGB2RGBA = 1, 1, 0, 0
COLOR_RGBA2GRAY, COLOR_BGRA2GRAY, COLOR_GRAY2RGBA, COLOR_GRAY2BGRA = 11, 10, 9, 9
COLOR_RGB2HSV, COLOR_HSV2RGB, COLOR_RGB2YCrCb, COLOR_YCrCb2RGB = 41, 55, 37, 39
IMREAD_UNCHANGED, IMREAD_GRAYSCALE, IMREAD_COLOR, IMREAD_ANYDEPTH = -1, 0, 1, 2
IMWRITE_JPEG_QUALITY, IMWRITE_PNG_COMPRESSION = 1, 16
MORPH_RECT, MORPH_CROSS, MORPH_ELLIPSE = 0, 1, 2
MORPH_ERODE, MORPH_DILATE, MORPH_OPEN, MORPH_CLOSE, MORPH_GRADIENT = 0, 1, 2, 3, 4
LINE_4, LINE_8, LINE_AA, FILLED = 4, 8, 16, -1
THRESH_BINARY, THRESH_BINARY_INV = 0, 1
NORM_MINMAX, NORM_HAMMING, NORM_L2 = 32, 6, 4
RETR_EXTERNAL, RETR_LIST, CHAIN_APPROX_NONE, CHAIN_APPROX_SIMPLE = 0, 1, 1, 2
DIST_L1, DIST_L2, DIST_HUBER, DIST_LABEL_PIXEL = 1, 2, 7, 1
TERM_CRITERIA_EPS, TERM_CRITERIA_COUNT, TERM_CRITERIA_MAX_ITER = 2, 1, 1
RANSAC, LMEDS = 8, 4
TM_CCOEFF_NORMED = 5
HISTCMP_CORREL = 0
ADAPTIVE_THRESH_MEAN_C = 0
INPAINT_TELEA = 1
RECURS_FILTER = 1
SOLVEPNP_ITERATIVE, SOLVEPNP_IPPE = 0, 6
FONT_HERSHEY_SIMPLEX = 0
COLORMAP_INFERNO, COLORMAP_TWILIGHT = 14, 18


def __getattr__(name: str):
    if name.startswith("__"):
        raise AttributeError(name)

    def missing(*_args, **_kwargs):
        raise error(f"Not available on Android: {name} needs OpenCV, which has no Android build")

    return missing


def _float(src: np.ndarray) -> np.ndarray:
    return src.astype(np.float32, copy=False)


def _like(out: np.ndarray, src: np.ndarray) -> np.ndarray:
    if np.issubdtype(src.dtype, np.integer):
        info = np.iinfo(src.dtype)
        return np.clip(np.rint(out), info.min, info.max).astype(src.dtype)
    return out.astype(src.dtype, copy=False)


def _sample(src: np.ndarray, x: np.ndarray, y: np.ndarray, interpolation: int, border: int, value) -> np.ndarray:
    """Bilinear (or nearest) sampling of src at float coordinates, with OpenCV's border modes."""
    h, w = src.shape[:2]
    image = _float(src)
    if interpolation == INTER_NEAREST:
        xi, yi = np.rint(x).astype(np.int64), np.rint(y).astype(np.int64)
        inside = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
        out = image[np.clip(yi, 0, h - 1), np.clip(xi, 0, w - 1)]
    else:
        x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
        fx, fy = (x - x0).astype(np.float32), (y - y0).astype(np.float32)
        if image.ndim == 3:
            fx, fy = fx[..., None], fy[..., None]
        a = image[np.clip(y0, 0, h - 1), np.clip(x0, 0, w - 1)]
        b = image[np.clip(y0, 0, h - 1), np.clip(x0 + 1, 0, w - 1)]
        c = image[np.clip(y0 + 1, 0, h - 1), np.clip(x0, 0, w - 1)]
        d = image[np.clip(y0 + 1, 0, h - 1), np.clip(x0 + 1, 0, w - 1)]
        out = (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy
        inside = (x >= -0.5) & (x <= w - 0.5) & (y >= -0.5) & (y <= h - 0.5)
    if border == BORDER_CONSTANT:
        fill = np.asarray(value if value is not None else 0, dtype=np.float32)
        if image.ndim == 3 and fill.ndim == 1 and fill.size < image.shape[2]:
            fill = np.pad(fill, (0, image.shape[2] - fill.size))
        if image.ndim == 3 and fill.ndim == 1:
            fill = fill[: image.shape[2]]
        out = np.where(inside[..., None] if image.ndim == 3 else inside, out, fill)
    return _like(out, src)


def resize(src, dsize, dst=None, fx=0, fy=0, interpolation=INTER_LINEAR):
    h, w = src.shape[:2]
    width, height = (int(dsize[0]), int(dsize[1])) if dsize and dsize[0] else (max(1, round(w * fx)), max(1, round(h * fy)))
    if interpolation == INTER_AREA and width <= w and height <= h:
        if w % width == 0 and h % height == 0:
            sy, sx = h // height, w // width
            shaped = _float(src).reshape(height, sy, width, sx, *src.shape[2:])
            return _like(shaped.mean(axis=(1, 3)), src)
    ys = (np.arange(height, dtype=np.float32) + 0.5) * (h / height) - 0.5
    xs = (np.arange(width, dtype=np.float32) + 0.5) * (w / width) - 0.5
    gx, gy = np.meshgrid(xs, ys)
    mode = INTER_NEAREST if interpolation == INTER_NEAREST else INTER_LINEAR
    return _sample(src, gx, gy, mode, BORDER_REPLICATE, None)


def cvtColor(src, code, dst=None, dstCn=0):  # noqa: N802
    image = src
    if code in (COLOR_BGR2RGB, COLOR_BGRA2RGBA):
        channels = [2, 1, 0] + ([3] if image.shape[2] == 4 else [])
        return np.ascontiguousarray(image[..., channels])
    if code == COLOR_BGR2RGBA:
        alpha = np.full(image.shape[:2] + (1,), 255 if image.dtype == np.uint8 else 1, image.dtype)
        return np.concatenate([image[..., [2, 1, 0]], alpha], axis=2)
    if code == COLOR_RGBA2BGR:
        return np.ascontiguousarray(image[..., [2, 1, 0]])
    if code == COLOR_BGRA2BGR:
        return np.ascontiguousarray(image[..., :3])
    if code == COLOR_BGR2BGRA:
        alpha = np.full(image.shape[:2] + (1,), 255 if image.dtype == np.uint8 else 1, image.dtype)
        return np.concatenate([image, alpha], axis=2)
    if code in (COLOR_BGR2GRAY, COLOR_BGRA2GRAY, COLOR_RGB2GRAY, COLOR_RGBA2GRAY):
        weights = [0.114, 0.587, 0.299] if code in (COLOR_BGR2GRAY, COLOR_BGRA2GRAY) else [0.299, 0.587, 0.114]
        return _like(_float(image[..., :3]) @ np.asarray(weights, np.float32), image)
    if code in (COLOR_GRAY2BGR, COLOR_GRAY2BGRA):
        grey = image if image.ndim == 2 else image[..., 0]
        out = np.repeat(grey[..., None], 3, axis=2)
        return cvtColor(out, COLOR_BGR2BGRA) if code == COLOR_GRAY2BGRA else out
    if code in (COLOR_RGB2HSV, COLOR_HSV2RGB, COLOR_RGB2YCrCb, COLOR_YCrCb2RGB):
        mode = {COLOR_RGB2HSV: ("RGB", "HSV"), COLOR_HSV2RGB: ("HSV", "RGB"), COLOR_RGB2YCrCb: ("RGB", "YCbCr"), COLOR_YCrCb2RGB: ("YCbCr", "RGB")}[code]
        data = image.astype(np.uint8)
        if mode[0] == "YCbCr":
            data = data[..., [0, 2, 1]]
        out = np.asarray(Image.fromarray(data, mode[0]).convert(mode[1]))
        if mode[0] == "HSV" or mode[1] == "HSV":
            out = out.copy()
            if mode[1] == "HSV":
                out[..., 0] = (out[..., 0].astype(np.uint16) * 180 // 256).astype(np.uint8)
        return out[..., [0, 2, 1]] if mode[1] == "YCbCr" else out
    raise error(f"Not available on Android: cvtColor code {code}")


def _kernel_1d(size: int, sigma: float) -> np.ndarray:
    if sigma <= 0:
        sigma = 0.3 * ((size - 1) * 0.5 - 1) + 0.8
    half = size // 2
    x = np.arange(-half, half + 1, dtype=np.float32)
    k = np.exp(-(x * x) / (2 * sigma * sigma))
    return k / k.sum()


def getGaussianKernel(ksize, sigma, ktype=CV_64F):  # noqa: N802
    return _kernel_1d(int(ksize), float(sigma)).reshape(-1, 1).astype(np.float64)


def _pad(image: np.ndarray, ry: int, rx: int, border: int) -> np.ndarray:
    widths = [(ry, ry), (rx, rx)] + [(0, 0)] * (image.ndim - 2)
    mode = {BORDER_CONSTANT: "constant", BORDER_REPLICATE: "edge", BORDER_REFLECT: "symmetric"}.get(border, "reflect")
    return np.pad(image, widths, mode=mode)


def sepFilter2D(src, ddepth, kernelX, kernelY, dst=None, anchor=None, delta=0, borderType=BORDER_REFLECT_101):  # noqa: N802
    kx, ky = np.ravel(kernelX).astype(np.float32), np.ravel(kernelY).astype(np.float32)
    rx, ry = len(kx) // 2, len(ky) // 2
    padded = _pad(_float(src), ry, rx, borderType)
    h, w = src.shape[:2]
    rows = sum(padded[:, i:i + w] * kx[i] for i in range(len(kx)))
    out = sum(rows[j:j + h] * ky[j] for j in range(len(ky))) + delta
    return out if ddepth in (CV_32F, CV_64F) else _like(out, src)


def GaussianBlur(src, ksize, sigmaX, dst=None, sigmaY=0, borderType=BORDER_REFLECT_101):  # noqa: N802
    kw, kh = int(ksize[0]), int(ksize[1])
    sy = sigmaY or sigmaX
    if kw <= 0:
        kw = max(3, int(round(sigmaX * 6 + 1)) | 1)
    if kh <= 0:
        kh = max(3, int(round(sy * 6 + 1)) | 1)
    if max(kw, kh) > 31 and src.ndim in (2, 3):
        radius = (sigmaX if sigmaX > 0 else kw / 6.0)
        if src.dtype == np.uint8 and (src.ndim == 2 or src.shape[2] in (3, 4)):
            mode = "L" if src.ndim == 2 else ("RGB" if src.shape[2] == 3 else "RGBA")
            return np.asarray(Image.fromarray(src, mode).filter(ImageFilter.GaussianBlur(radius)))
    return sepFilter2D(src, -1, _kernel_1d(kw, sigmaX), _kernel_1d(kh, sy), borderType=borderType)


def blur(src, ksize, dst=None, anchor=None, borderType=BORDER_REFLECT_101):
    kw, kh = int(ksize[0]), int(ksize[1])
    return sepFilter2D(src, -1, np.full(kw, 1 / kw, np.float32), np.full(kh, 1 / kh, np.float32), borderType=borderType)


def boxFilter(src, ddepth, ksize, dst=None, anchor=None, normalize=True, borderType=BORDER_REFLECT_101):  # noqa: N802
    kw, kh = int(ksize[0]), int(ksize[1])
    scale = (1 / kw, 1 / kh) if normalize else (1.0, 1.0)
    return sepFilter2D(src, ddepth, np.full(kw, scale[0], np.float32), np.full(kh, scale[1], np.float32), borderType=borderType)


def filter2D(src, ddepth, kernel, dst=None, anchor=None, delta=0, borderType=BORDER_REFLECT_101):  # noqa: N802
    k = np.asarray(kernel, np.float32)
    ry, rx = k.shape[0] // 2, k.shape[1] // 2
    padded = _pad(_float(src), ry, rx, borderType)
    h, w = src.shape[:2]
    out = sum(padded[j:j + h, i:i + w] * k[j, i] for j in range(k.shape[0]) for i in range(k.shape[1])) + delta
    return out if ddepth in (CV_32F, CV_64F) else _like(out, src)


def Sobel(src, ddepth, dx, dy, dst=None, ksize=3, scale=1, delta=0, borderType=BORDER_REFLECT_101):  # noqa: N802
    smooth, diff = np.array([1, 2, 1], np.float32), np.array([-1, 0, 1], np.float32)
    kx, ky = (diff if dx else smooth), (diff if dy else smooth)
    out = sepFilter2D(src, CV_32F, kx, ky, borderType=borderType) * scale + delta
    return out if ddepth in (CV_32F, CV_64F) or not np.issubdtype(src.dtype, np.integer) else _like(out, src)


def Laplacian(src, ddepth, dst=None, ksize=1, scale=1, delta=0, borderType=BORDER_REFLECT_101):  # noqa: N802
    return filter2D(src, CV_32F if ddepth in (CV_32F, CV_64F) else -1, np.array([[0, 1, 0], [1, -4, 1], [0, 1, 0]], np.float32) * scale, delta=delta, borderType=borderType)


def medianBlur(src, ksize):  # noqa: N802
    if src.dtype == np.uint8 and (src.ndim == 2 or src.shape[2] in (3, 4)):
        mode = "L" if src.ndim == 2 else ("RGB" if src.shape[2] == 3 else "RGBA")
        return np.asarray(Image.fromarray(src, mode).filter(ImageFilter.MedianFilter(int(ksize))))
    raise error("Not available on Android: medianBlur of this image type")


def bilateralFilter(src, d, sigmaColor, sigmaSpace, dst=None, borderType=BORDER_DEFAULT):  # noqa: N802
    return GaussianBlur(src, (0, 0), max(0.5, sigmaSpace / 3.0))


def edgePreservingFilter(src, dst=None, flags=RECURS_FILTER, sigma_s=60, sigma_r=0.4):  # noqa: N802
    smooth = _float(GaussianBlur(src, (0, 0), max(0.5, sigma_s / 12.0)))
    data = _float(src)
    weight = np.exp(-np.abs(data - smooth).mean(axis=-1, keepdims=data.ndim == 3) / max(1e-3, sigma_r * 255.0))
    return _like(data * (1 - weight) + smooth * weight, src)


def Canny(image, threshold1, threshold2, edges=None, apertureSize=3, L2gradient=False):  # noqa: N802, N803
    grey = cvtColor(image, COLOR_BGR2GRAY) if image.ndim == 3 else image
    gx, gy = Sobel(grey, CV_32F, 1, 0), Sobel(grey, CV_32F, 0, 1)
    size = np.sqrt(gx * gx + gy * gy) if L2gradient else np.abs(gx) + np.abs(gy)
    low, high = min(threshold1, threshold2), max(threshold1, threshold2)
    strong = size >= high
    near = _morph(strong.astype(np.uint8), np.ones((3, 3), np.uint8), 1, np.max).astype(bool)
    return np.where(strong | ((size >= low) & near), 255, 0).astype(np.uint8)


def adaptiveThreshold(src, maxValue, adaptiveMethod, thresholdType, blockSize, C, dst=None):  # noqa: N802, N803
    mean = boxFilter(src, CV_32F, (int(blockSize), int(blockSize)), borderType=BORDER_REPLICATE)
    above = _float(src) > mean - C
    return np.where(above if thresholdType == THRESH_BINARY else ~above, maxValue, 0).astype(np.uint8)


def distanceTransformWithLabels(src, distanceType, maskSize, labels=None, labelType=DIST_LABEL_PIXEL):  # noqa: N802, N803
    seeds = np.argwhere(np.asarray(src) == 0)
    h, w = src.shape[:2]
    if not len(seeds):
        return np.full((h, w), np.float32(np.inf)), np.zeros((h, w), np.int32)
    if len(seeds) > 20000:
        raise error("Not available on Android: distanceTransform of a large mask needs OpenCV, which has no Android build")
    distance = np.empty((h, w), np.float32)
    nearest = np.empty((h, w), np.int32)
    ys, xs = seeds[:, 0].astype(np.float32), seeds[:, 1].astype(np.float32)
    columns = np.arange(w, dtype=np.float32)
    rows = max(1, int(4_000_000 // max(1, w * len(seeds))))
    for top in range(0, h, rows):
        y = np.arange(top, min(h, top + rows), dtype=np.float32)[:, None, None]
        d2 = (y - ys) ** 2 + (columns[None, :, None] - xs) ** 2
        pick = d2.argmin(axis=2)
        nearest[top:top + rows] = pick + 1
        distance[top:top + rows] = np.sqrt(np.take_along_axis(d2, pick[..., None], axis=2)[..., 0])
    return distance, nearest


def distanceTransform(src, distanceType, maskSize, dst=None, dstType=CV_32F):  # noqa: N802, N803
    return distanceTransformWithLabels(src, distanceType, maskSize)[0]


def getStructuringElement(shape, ksize, anchor=None):  # noqa: N802
    w, h = int(ksize[0]), int(ksize[1])
    if shape == MORPH_ELLIPSE:
        y, x = np.ogrid[:h, :w]
        cy, cx = (h - 1) / 2, (w - 1) / 2
        return ((((x - cx) / max(cx, 0.5)) ** 2 + ((y - cy) / max(cy, 0.5)) ** 2) <= 1).astype(np.uint8)
    if shape == MORPH_CROSS:
        k = np.zeros((h, w), np.uint8)
        k[h // 2, :], k[:, w // 2] = 1, 1
        return k
    return np.ones((h, w), np.uint8)


def _morph(src, kernel, iterations, pick):
    k = np.ones((3, 3), np.uint8) if kernel is None else np.asarray(kernel)
    ry, rx = k.shape[0] // 2, k.shape[1] // 2
    out = src
    for _ in range(max(1, int(iterations))):
        padded = _pad(out, ry, rx, BORDER_REPLICATE)
        h, w = out.shape[:2]
        shifted = [padded[j:j + h, i:i + w] for j in range(k.shape[0]) for i in range(k.shape[1]) if k[j, i]]
        out = pick(np.stack(shifted), axis=0).astype(src.dtype)
    return out


def dilate(src, kernel, dst=None, anchor=None, iterations=1, borderType=BORDER_CONSTANT, borderValue=None):
    return _morph(src, kernel, iterations, np.max)


def erode(src, kernel, dst=None, anchor=None, iterations=1, borderType=BORDER_CONSTANT, borderValue=None):
    return _morph(src, kernel, iterations, np.min)


def morphologyEx(src, op, kernel, dst=None, anchor=None, iterations=1, borderType=BORDER_CONSTANT, borderValue=None):  # noqa: N802
    if op == MORPH_OPEN:
        return dilate(erode(src, kernel, iterations=iterations), kernel, iterations=iterations)
    if op == MORPH_CLOSE:
        return erode(dilate(src, kernel, iterations=iterations), kernel, iterations=iterations)
    if op == MORPH_GRADIENT:
        return _like(_float(dilate(src, kernel)) - _float(erode(src, kernel)), src)
    return dilate(src, kernel, iterations=iterations) if op == MORPH_DILATE else erode(src, kernel, iterations=iterations)


def _affine_grid(matrix, dsize, inverse):
    m = np.vstack([np.asarray(matrix, np.float64).reshape(2, 3), [0, 0, 1]])
    inv = m if inverse else np.linalg.inv(m)
    w, h = int(dsize[0]), int(dsize[1])
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float64), np.arange(h, dtype=np.float64))
    return (inv[0, 0] * gx + inv[0, 1] * gy + inv[0, 2]).astype(np.float32), (inv[1, 0] * gx + inv[1, 1] * gy + inv[1, 2]).astype(np.float32)


def warpAffine(src, M, dsize, dst=None, flags=INTER_LINEAR, borderMode=BORDER_CONSTANT, borderValue=None):  # noqa: N802, N803
    x, y = _affine_grid(M, dsize, bool(flags & WARP_INVERSE_MAP))
    return _sample(src, x, y, flags & 7, borderMode, borderValue)


def warpPerspective(src, M, dsize, dst=None, flags=INTER_LINEAR, borderMode=BORDER_CONSTANT, borderValue=None):  # noqa: N802, N803
    m = np.asarray(M, np.float64)
    inv = m if flags & WARP_INVERSE_MAP else np.linalg.inv(m)
    w, h = int(dsize[0]), int(dsize[1])
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float64), np.arange(h, dtype=np.float64))
    z = inv[2, 0] * gx + inv[2, 1] * gy + inv[2, 2]
    z = np.where(np.abs(z) < 1e-12, 1e-12, z)
    x = (inv[0, 0] * gx + inv[0, 1] * gy + inv[0, 2]) / z
    y = (inv[1, 0] * gx + inv[1, 1] * gy + inv[1, 2]) / z
    return _sample(src, x.astype(np.float32), y.astype(np.float32), flags & 7, borderMode, borderValue)


def remap(src, map1, map2, interpolation, dst=None, borderMode=BORDER_CONSTANT, borderValue=None):
    if map2 is None and np.asarray(map1).ndim == 3:
        map1, map2 = map1[..., 0], map1[..., 1]
    return _sample(src, np.asarray(map1, np.float32), np.asarray(map2, np.float32), interpolation & 7, borderMode, borderValue)


def getRotationMatrix2D(center, angle, scale):  # noqa: N802
    a = np.deg2rad(angle)
    alpha, beta = scale * np.cos(a), scale * np.sin(a)
    cx, cy = center
    return np.array([[alpha, beta, (1 - alpha) * cx - beta * cy], [-beta, alpha, beta * cx + (1 - alpha) * cy]], np.float64)


def getAffineTransform(src, dst):  # noqa: N802
    s, d = np.asarray(src, np.float64).reshape(3, 2), np.asarray(dst, np.float64).reshape(3, 2)
    a = np.hstack([s, np.ones((3, 1))])
    return np.linalg.solve(a, d).T


def invertAffineTransform(M):  # noqa: N802, N803
    m = np.vstack([np.asarray(M, np.float64).reshape(2, 3), [0, 0, 1]])
    return np.linalg.inv(m)[:2]


def getPerspectiveTransform(src, dst, solveMethod=0):  # noqa: N802, N803
    s, d = np.asarray(src, np.float64).reshape(4, 2), np.asarray(dst, np.float64).reshape(4, 2)
    rows, rhs = [], []
    for (x, y), (u, v) in zip(s, d):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        rhs += [u, v]
    h = np.linalg.solve(np.asarray(rows), np.asarray(rhs))
    return np.append(h, 1.0).reshape(3, 3)


def perspectiveTransform(src, m):  # noqa: N802
    pts = np.asarray(src, np.float64)
    flat = pts.reshape(-1, pts.shape[-1])
    full = np.hstack([flat, np.ones((len(flat), 1))]) @ np.asarray(m, np.float64).T
    return (full[:, :-1] / full[:, -1:]).reshape(pts.shape).astype(pts.dtype)


def transform(src, m):
    pts = np.asarray(src, np.float64)
    mat = np.asarray(m, np.float64)
    flat = pts.reshape(-1, pts.shape[-1])
    if mat.shape[1] == flat.shape[1] + 1:
        flat = np.hstack([flat, np.ones((len(flat), 1))])
    return (flat @ mat.T).reshape(pts.shape[:-1] + (mat.shape[0],)).astype(pts.dtype)


def addWeighted(src1, alpha, src2, beta, gamma, dst=None, dtype=-1):  # noqa: N802
    return _like(_float(src1) * alpha + _float(src2) * beta + gamma, src1)


def absdiff(src1, src2, dst=None):
    return _like(np.abs(_float(src1) - _float(src2)), src1)


def magnitude(x, y, magnitude=None):
    return np.sqrt(_float(x) ** 2 + _float(y) ** 2)


def convertScaleAbs(src, dst=None, alpha=1, beta=0):  # noqa: N802
    return np.clip(np.rint(np.abs(_float(src) * alpha + beta)), 0, 255).astype(np.uint8)


def merge(mv, dst=None):
    return np.dstack(list(mv))


def split(m, mv=None):
    return tuple(m[..., i] for i in range(m.shape[2]))


def flip(src, flipCode, dst=None):  # noqa: N803
    if flipCode == 0:
        return np.ascontiguousarray(src[::-1])
    if flipCode > 0:
        return np.ascontiguousarray(src[:, ::-1])
    return np.ascontiguousarray(src[::-1, ::-1])


def min(src1, src2, dst=None):  # noqa: A001
    return np.minimum(src1, src2)


def max(src1, src2, dst=None):  # noqa: A001
    return np.maximum(src1, src2)


def bitwise_and(src1, src2, dst=None, mask=None):
    return np.bitwise_and(src1, src2)


def bitwise_or(src1, src2, dst=None, mask=None):
    return np.bitwise_or(src1, src2)


def bitwise_not(src, dst=None, mask=None):
    return np.bitwise_not(src)


def threshold(src, thresh, maxval, type, dst=None):  # noqa: A002
    above = src > thresh
    out = np.where(above if type == THRESH_BINARY else ~above, maxval, 0).astype(src.dtype)
    return float(thresh), out


def normalize(src, dst=None, alpha=1, beta=0, norm_type=NORM_L2, dtype=-1, mask=None):
    data = _float(src)
    if norm_type == NORM_MINMAX:
        low, high = float(data.min()), float(data.max())
        scale = (beta - alpha) / (high - low) if high > low else 0.0
        out = (data - low) * scale + alpha
    else:
        norm = float(np.sqrt((data * data).sum()))
        out = data * (alpha / norm) if norm else data
    return out if dtype in (CV_32F, CV_64F) or not np.issubdtype(src.dtype, np.integer) else _like(out, src)


def minMaxLoc(src, mask=None):  # noqa: N802
    flat = np.asarray(src)
    low, high = np.unravel_index(np.argmin(flat), flat.shape), np.unravel_index(np.argmax(flat), flat.shape)
    return float(flat[low]), float(flat[high]), (int(low[1]), int(low[0])), (int(high[1]), int(high[0]))


def LUT(src, lut, dst=None):  # noqa: N802
    table = np.asarray(lut).reshape(256, -1)
    return table[src].reshape(src.shape) if table.shape[1] == 1 else table[src[..., 0], 0]


def equalizeHist(src, dst=None):  # noqa: N802
    hist = np.bincount(src.ravel(), minlength=256)
    cdf = hist.cumsum()
    low = cdf[np.nonzero(cdf)][0] if cdf.any() else 0
    lut = np.clip(np.rint((cdf - low) * 255.0 / max(1, cdf[-1] - low)), 0, 255).astype(np.uint8)
    return lut[src]


def calcHist(images, channels, mask, histSize, ranges, hist=None, accumulate=False):  # noqa: N802, N803
    data = np.asarray(images[0])[..., channels[0]] if np.asarray(images[0]).ndim == 3 else np.asarray(images[0])
    if mask is not None:
        data = data[np.asarray(mask) > 0]
    counts, _ = np.histogram(data, bins=histSize[0], range=(ranges[0], ranges[1]))
    return counts.astype(np.float32).reshape(-1, 1)


def compareHist(H1, H2, method):  # noqa: N803
    a, b = np.ravel(H1).astype(np.float64), np.ravel(H2).astype(np.float64)
    a, b = a - a.mean(), b - b.mean()
    denom = np.sqrt((a * a).sum() * (b * b).sum())
    return float((a * b).sum() / denom) if denom else 1.0


def applyColorMap(src, colormap, dst=None):  # noqa: N802
    t = np.linspace(0, 1, 256)
    stops = {COLORMAP_INFERNO: [(0, 0, 4), (87, 16, 110), (188, 55, 84), (249, 142, 9), (252, 255, 164)],
             COLORMAP_TWILIGHT: [(226, 217, 226), (94, 128, 185), (47, 20, 66), (180, 87, 75), (226, 217, 226)]}.get(colormap)
    if stops is None:
        raise error(f"Not available on Android: colour map {colormap}")
    at = np.linspace(0, 1, len(stops))
    rgb = np.stack([np.interp(t, at, [s[i] for s in stops]) for i in range(3)], axis=1).astype(np.uint8)
    grey = src if src.ndim == 2 else src[..., 0]
    return rgb[grey][..., ::-1].copy()


def _pil_mode(image: np.ndarray) -> str:
    return "L" if image.ndim == 2 else {3: "RGB", 4: "RGBA"}[image.shape[2]]


def _colour(color, image: np.ndarray):
    values = [int(round(c)) for c in (color if isinstance(color, (tuple, list, np.ndarray)) else [color])]
    if image.ndim == 2:
        return values[0]
    values = (values + [255] * 4)[: image.shape[2]]
    values[0], values[2] = values[2], values[0]
    return tuple(values)


def _draw(image: np.ndarray, paint) -> None:
    if image.dtype != np.uint8:
        canvas = Image.fromarray(np.zeros(image.shape[:2], np.uint8), "L")
        paint(ImageDraw.Draw(canvas), 255, True)
        hit = np.asarray(canvas) > 0
        image[hit] = paint.value
        return
    canvas = Image.fromarray(image, _pil_mode(image))
    paint(ImageDraw.Draw(canvas), None, False)
    image[...] = np.asarray(canvas)


class _Paint:
    def __init__(self, image, color, action):
        self.value = np.asarray(color if isinstance(color, (tuple, list, np.ndarray)) else [color], image.dtype)[: (image.shape[2] if image.ndim == 3 else 1)]
        if image.ndim == 2:
            self.value = self.value[0]
        self.fill = _colour(color, image) if image.dtype == np.uint8 else None
        self.action = action

    def __call__(self, draw, mono, masked):
        self.action(draw, mono if masked else self.fill)


def rectangle(img, pt1, pt2, color, thickness=1, lineType=LINE_8, shift=0):  # noqa: N803
    box = [tuple(map(int, pt1)), tuple(map(int, pt2))]
    _draw(img, _Paint(img, color, lambda d, c: d.rectangle(box, fill=c if thickness < 0 else None, outline=None if thickness < 0 else c, width=max(1, thickness))))
    return img


def circle(img, center, radius, color, thickness=1, lineType=LINE_8, shift=0):  # noqa: N803
    x, y, r = int(center[0]), int(center[1]), int(radius)
    box = [(x - r, y - r), (x + r, y + r)]
    _draw(img, _Paint(img, color, lambda d, c: d.ellipse(box, fill=c if thickness < 0 else None, outline=None if thickness < 0 else c, width=max(1, thickness))))
    return img


def line(img, pt1, pt2, color, thickness=1, lineType=LINE_8, shift=0):  # noqa: N803
    points = [tuple(map(int, pt1)), tuple(map(int, pt2))]
    _draw(img, _Paint(img, color, lambda d, c: d.line(points, fill=c, width=max(1, thickness))))
    return img


def _polygons(pts):
    return [[tuple(map(int, p)) for p in np.asarray(poly).reshape(-1, 2)] for poly in pts]


def fillPoly(img, pts, color, lineType=LINE_8, shift=0, offset=None):  # noqa: N802, N803
    polys = _polygons(pts)
    _draw(img, _Paint(img, color, lambda d, c: [d.polygon(p, fill=c) for p in polys if len(p) >= 3]))
    return img


def fillConvexPoly(img, points, color, lineType=LINE_8, shift=0):  # noqa: N802, N803
    return fillPoly(img, [points], color)


def polylines(img, pts, isClosed, color, thickness=1, lineType=LINE_8, shift=0):  # noqa: N803
    polys = _polygons(pts)
    _draw(img, _Paint(img, color, lambda d, c: [d.line(p + ([p[0]] if isClosed else []), fill=c, width=max(1, thickness)) for p in polys]))
    return img


def putText(img, text, org, fontFace, fontScale, color, thickness=1, lineType=LINE_8, bottomLeftOrigin=False):  # noqa: N802, N803
    _draw(img, _Paint(img, color, lambda d, c: d.text((int(org[0]), int(org[1]) - int(12 * fontScale)), str(text), fill=c)))
    return img


def contourArea(contour, oriented=False):  # noqa: N802
    p = np.asarray(contour, np.float64).reshape(-1, 2)
    area = 0.5 * float(np.dot(p[:, 0], np.roll(p[:, 1], -1)) - np.dot(p[:, 1], np.roll(p[:, 0], -1)))
    return area if oriented else abs(area)


def arcLength(curve, closed):  # noqa: N802
    p = np.asarray(curve, np.float64).reshape(-1, 2)
    seg = np.diff(np.vstack([p, p[:1]]) if closed else p, axis=0)
    return float(np.sqrt((seg * seg).sum(axis=1)).sum())


def boundingRect(array):  # noqa: N802
    p = np.asarray(array).reshape(-1, 2)
    x0, y0 = p.min(axis=0)
    x1, y1 = p.max(axis=0)
    return int(x0), int(y0), int(x1 - x0 + 1), int(y1 - y0 + 1)


def _decode(data: bytes, flags: int):
    image = Image.open(io.BytesIO(data))
    if flags == IMREAD_GRAYSCALE:
        return np.asarray(image.convert("L"))
    if image.mode in ("I;16", "I;16B", "I") and flags in (IMREAD_UNCHANGED, IMREAD_ANYDEPTH):
        return np.asarray(image).astype(np.uint16)
    keep_alpha = flags == IMREAD_UNCHANGED and image.mode in ("RGBA", "LA", "PA")
    rgb = np.asarray(image.convert("RGBA" if keep_alpha else "RGB"))
    return np.ascontiguousarray(rgb[..., [2, 1, 0, 3]] if keep_alpha else rgb[..., ::-1])


def imread(filename, flags=IMREAD_COLOR):
    try:
        with open(filename, "rb") as handle:
            return _decode(handle.read(), flags)
    except (OSError, ValueError):
        return None


def imdecode(buf, flags):
    try:
        return _decode(np.asarray(buf, np.uint8).tobytes(), flags)
    except (OSError, ValueError):
        return None


def _encode(ext: str, img: np.ndarray, params) -> bytes:
    options = dict(zip(params[::2], params[1::2])) if params else {}
    image = img
    if image.ndim == 3:
        image = image[..., [2, 1, 0, 3]] if image.shape[2] == 4 else image[..., ::-1]
    if image.dtype == np.uint16 and image.ndim == 2:
        picture = Image.fromarray(image.astype(np.uint16), "I;16")
    else:
        picture = Image.fromarray(np.ascontiguousarray(image.astype(np.uint8)), _pil_mode(image))
    out = io.BytesIO()
    kind = ext.lower().lstrip(".")
    if kind in ("jpg", "jpeg"):
        picture.convert("RGB").save(out, "JPEG", quality=int(options.get(IMWRITE_JPEG_QUALITY, 95)))
    elif kind == "webp":
        picture.save(out, "WEBP")
    else:
        picture.save(out, "PNG", compress_level=int(options.get(IMWRITE_PNG_COMPRESSION, 3)))
    return out.getvalue()


def imencode(ext, img, params=None):
    return True, np.frombuffer(_encode(ext, img, params), np.uint8)


def imwrite(filename, img, params=None):
    data = _encode(str(filename).rsplit(".", 1)[-1], img, params)
    with open(filename, "wb") as handle:
        handle.write(data)
    return True


def setNumThreads(nthreads):  # noqa: N802
    return None


def setUseOptimized(onoff):  # noqa: N802
    return None
