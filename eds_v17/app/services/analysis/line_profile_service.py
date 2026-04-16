import math
import numpy as np

try:
    from scipy.ndimage import map_coordinates  # type: ignore
except Exception:
    map_coordinates = None


class LineProfileService:
    @staticmethod
    def extract(image2d, start_xy, end_xy, width_px=1, num_samples=None):
        image = np.asarray(image2d, dtype=float)
        if image.ndim != 2:
            raise ValueError('Line profile expects a 2D image')
        x0, y0 = float(start_xy[0]), float(start_xy[1])
        x1, y1 = float(end_xy[0]), float(end_xy[1])
        dx = x1 - x0
        dy = y1 - y0
        length = float(math.hypot(dx, dy))
        if length == 0:
            raise ValueError('Start and end points must be different')
        if num_samples is None:
            num_samples = int(max(2, round(length)))
        t = np.linspace(0.0, 1.0, int(num_samples))
        xs = x0 + dx * t
        ys = y0 + dy * t
        perp_x = -dy / length
        perp_y = dx / length
        width_px = int(max(1, width_px))
        offsets = np.arange(-(width_px // 2), width_px // 2 + 1, dtype=float)
        rows = []
        for off in offsets:
            ox = xs + perp_x * off
            oy = ys + perp_y * off
            if map_coordinates is not None:
                row = map_coordinates(image, [oy, ox], order=1, mode='nearest')
            else:
                ix = np.clip(np.round(ox).astype(int), 0, image.shape[1] - 1)
                iy = np.clip(np.round(oy).astype(int), 0, image.shape[0] - 1)
                row = image[iy, ix]
            rows.append(np.asarray(row, dtype=float))
        stack = np.vstack(rows)
        profile = np.mean(stack, axis=0)
        distance = np.linspace(0.0, length, int(num_samples))
        return {
            'distance_px': distance,
            'intensity': profile,
            'start_xy': (x0, y0),
            'end_xy': (x1, y1),
            'width_px': width_px,
            'length_px': length,
        }
