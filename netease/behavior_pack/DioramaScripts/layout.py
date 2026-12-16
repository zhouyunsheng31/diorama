"""Shared logical layout for the minimap HUD and fullscreen map.

UI JSON is generated from these numbers at build time and the client uses
the same object for view size, logical unit and drag/tap conversion. Bedrock
scales the root screen to the device resolution; keeping the sampling grid
fixed preserves the cost and pixel parity of the original 64x48 HD bake.
"""

BIG_WIDTH = 320
BIG_HEIGHT = 222
TOP_BAR = 14
BOTTOM_BAR = 14
SMALL_WIDTH = 88
SMALL_HEIGHT = 117


class Layout(object):
    def __init__(self, big, root_w=None, root_h=None):
        self.big = bool(big)
        if self.big:
            self.root_w = BIG_WIDTH if root_w is None else max(256, int(root_w))
            self.root_h = BIG_HEIGHT if root_h is None else max(222, int(root_h))
            self.view_w, self.view_h = 64, 48
            self.unit = 4
            self.map_w, self.map_h = self.view_w * self.unit, self.view_h * self.unit
            self.top_h, self.bottom_h = TOP_BAR, BOTTOM_BAR
            self.map_x = (self.root_w - self.map_w) // 2
            self.map_y = self.top_h + 1
            self.bottom_y = self.map_y + self.map_h + 1
            self.quick_x = self.map_x + self.map_w + 3
            self.quick_w = 26
            self.drawer_w = 130
            self.drawer_h = self.map_h
            self.drawer_x = self.map_x + self.map_w - self.drawer_w - 1
            self.drawer_y = self.map_y
        else:
            self.root_w = SMALL_WIDTH
            self.root_h = SMALL_HEIGHT
            self.view_w, self.view_h = 40, 40
            self.unit = 2
            self.map_x, self.map_y = 4, 4
            self.map_w, self.map_h = 80, 80
            self.top_h = self.bottom_h = 0
            self.bottom_y = self.map_y + self.map_h
            self.quick_x = self.quick_w = 0
            self.drawer_x = self.drawer_y = 0
            self.drawer_w = self.drawer_h = 0

    def map_rect(self):
        return self.map_x, self.map_y, self.map_w, self.map_h

    def touch_cell(self, x, y):
        """Convert a map-local logical touch point to a view cell (i, j)."""
        if not (0 <= x < self.map_w and 0 <= y < self.map_h):
            return None
        return int(x // self.unit), int(y // self.unit)


def big_layout():
    return Layout(True)


def small_layout():
    return Layout(False)
