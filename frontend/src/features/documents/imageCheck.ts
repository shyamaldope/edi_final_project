/**
 * Quick quality check in the browser before uploading (SPEC F1, "live quality
 * feedback"). Same idea as the server check (backend/app/documents/quality.py):
 *   blur      = variance of the Laplacian of the grey image (sharp text = high)
 *   darkness  = mean grey level
 * It only WARNS ("Looks blurry, retake?"); the server makes the real decision.
 */

export interface ClientQuality {
  blur: number;
  brightness: number;
  issues: ("too_blurry" | "too_dark")[];
}

// Measured on a 1000 px wide copy, like the server, so the numbers are comparable.
const WIDTH = 1000;
const BLUR_LIMIT = 40;
const DARK_LIMIT = 50;

/** Grey levels (0..255) from RGBA pixels. */
export function toGrey(rgba: Uint8ClampedArray): Float32Array {
  const grey = new Float32Array(rgba.length / 4);
  for (let i = 0; i < grey.length; i++) {
    const [r, g, b] = [rgba[4 * i] ?? 0, rgba[4 * i + 1] ?? 0, rgba[4 * i + 2] ?? 0];
    grey[i] = 0.299 * r + 0.587 * g + 0.114 * b;
  }
  return grey;
}

/** Variance of the 4-neighbour Laplacian over the inner pixels. */
export function laplacianVariance(grey: Float32Array, width: number, height: number): number {
  const at = (i: number) => grey[i] ?? 0;
  let sum = 0;
  let sumSq = 0;
  let n = 0;
  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const i = y * width + x;
      const lap = at(i - 1) + at(i + 1) + at(i - width) + at(i + width) - 4 * at(i);
      sum += lap;
      sumSq += lap * lap;
      n++;
    }
  }
  if (n === 0) return 0;
  const mean = sum / n;
  return sumSq / n - mean * mean;
}

export function assess(grey: Float32Array, width: number, height: number): ClientQuality {
  const blur = laplacianVariance(grey, width, height);
  const brightness = grey.reduce((a, b) => a + b, 0) / Math.max(grey.length, 1);
  const issues: ClientQuality["issues"] = [];
  if (blur < BLUR_LIMIT) issues.push("too_blurry");
  if (brightness < DARK_LIMIT) issues.push("too_dark");
  return { blur, brightness, issues };
}

/** Check an image file. Returns null for PDFs or when the browser cannot decode it. */
export async function checkImageFile(file: File): Promise<ClientQuality | null> {
  if (!file.type.startsWith("image/") || typeof createImageBitmap !== "function") return null;
  try {
    const bitmap = await createImageBitmap(file);
    const height = Math.max(1, Math.round((bitmap.height * WIDTH) / bitmap.width));
    const canvas = document.createElement("canvas");
    canvas.width = WIDTH;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.drawImage(bitmap, 0, 0, WIDTH, height);
    const pixels = ctx.getImageData(0, 0, WIDTH, height).data;
    return assess(toGrey(pixels), WIDTH, height);
  } catch {
    return null;
  }
}
