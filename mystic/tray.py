"""Lazy pystray tray integration for the daemon."""

from __future__ import annotations


def make_icon_image():
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (64, 64), (18, 18, 24, 255))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((8, 8, 56, 56), radius=10, fill=(40, 40, 56, 255), outline=(255, 0, 80, 255), width=3)
    draw.line((18, 45, 25, 22, 32, 38, 39, 22, 46, 45), fill=(0, 220, 255, 255), width=4)
    return image


class Tray:
    def __init__(self, *, presets, on_apply, on_open_settings, on_cycle, on_quit):
        self.presets = presets
        self.on_apply = on_apply
        self.on_open_settings = on_open_settings
        self.on_cycle = on_cycle
        self.on_quit = on_quit
        self.icon = None
        self._pystray = None

    def _menu(self):
        MenuItem = self._pystray.MenuItem

        def apply_action(name):
            def action(icon, item):
                self.on_apply(name)
            return action

        def callback_action(callback):
            def action(icon, item):
                callback()
            return action

        # pystray actions must accept exactly (icon, menu_item). A factory is
        # used for each preset so the selected name is bound immediately.
        items = [MenuItem(name, apply_action(name)) for name in self.presets]
        items.extend([
            self._pystray.Menu.SEPARATOR,
            MenuItem("Open settings", callback_action(self.on_open_settings)),
            MenuItem("Cycle", callback_action(self.on_cycle)),
            MenuItem("Quit", callback_action(self.on_quit)),
        ])
        return self._pystray.Menu(*items)

    def start(self) -> None:
        import pystray

        self._pystray = pystray
        self.icon = pystray.Icon("mystic-light", make_icon_image(), "Mystic Light", self._menu())
        self.icon.run()

    def update(self, presets) -> None:
        self.presets = presets
        if self.icon is not None:
            self.icon.menu = self._menu()
            self.icon.update_menu()

    def stop(self) -> None:
        if self.icon is not None:
            self.icon.stop()
