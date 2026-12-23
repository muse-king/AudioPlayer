"""Add About to the Windows title-bar system menu on the WinForms UI thread."""
import ctypes as c
import logging
import os

from config import BASE_DIR

ABOUT = 0x1A10
SC_CLOSE = 0xF060
WM_SYSCOMMAND = 0x0112
WM_NCDESTROY = 0x0082


def show_about(owner):
    from System.Drawing import Color, ContentAlignment, Font, FontStyle, Image, Size
    from System.Windows.Forms import (Form, FormBorderStyle, FormStartPosition,
        Keys, Label, LinkArea, LinkBehavior, LinkLabel, PictureBox, PictureBoxSizeMode)

    box = Form()
    logo = Image.FromFile(str(BASE_DIR / 'static' / 'icon.png'))
    title_font = Font('Segoe UI', 15.0, FontStyle.Bold)
    body_font = Font('Segoe UI', 10.0)
    version_font = Font('Microsoft YaHei UI', 9.5)
    small_font = Font('Segoe UI', 9.5)
    try:
        box.Text = '关于 Audio Player'
        box.StartPosition = FormStartPosition.CenterParent
        box.FormBorderStyle = FormBorderStyle.FixedDialog
        box.ShowIcon = box.MaximizeBox = box.MinimizeBox = box.ShowInTaskbar = False
        scale = owner.DeviceDpi / 96
        box.ClientSize = Size(round(324 * scale), round(284 * scale))
        box.BackColor = Color.FromArgb(246, 246, 248)
        box.ForeColor = Color.FromArgb(29, 29, 31)
        secondary = Color.FromArgb(94, 94, 100)

        def row(control, top, height, text='', font=None, width=324):
            control.SetBounds(round((324-width)*scale/2), round(top*scale),
                              round(width*scale), round(height*scale))
            if text:
                control.Font = font
                control.Text = text
                control.TextAlign = ContentAlignment.MiddleCenter
            box.Controls.Add(control)
            return control

        icon = row(PictureBox(), 10, 120, width=120)
        icon.SizeMode = PictureBoxSizeMode.Zoom
        icon.Image = logo
        row(Label(), 133, 30, 'Audio Player', title_font)
        row(Label(), 164, 22, '版本 1.1.8', version_font).ForeColor = secondary

        prefix = 'Audio Player by '
        site = 'Muse-King.com'
        link = row(LinkLabel(), 201, 24, prefix + site, body_font)
        link.LinkArea = LinkArea(len(prefix), len(site))
        link.LinkBehavior = LinkBehavior.HoverUnderline
        link.LinkColor = link.VisitedLinkColor = Color.FromArgb(0, 102, 204)
        link.ActiveLinkColor = Color.FromArgb(0, 72, 155)
        link.LinkClicked += lambda sender, event: os.startfile('https://muse-king.com/')
        row(Label(), 234, 22, '© 2026 Muse-King', small_font).ForeColor = secondary

        def on_key(sender, event):
            if event.KeyCode == Keys.Escape:
                event.SuppressKeyPress = True
                box.Close()

        box.KeyPreview = True
        box.KeyDown += on_key
        box.ShowDialog(owner)
    finally:
        box.Dispose()
        for font in (title_font, body_font, version_font, small_font):
            font.Dispose()
        logo.Dispose()


def install(form):
    from System import Action
    ptr, uint, word, result = c.c_void_p, c.c_uint, c.c_size_t, c.c_ssize_t
    proc = c.WINFUNCTYPE(result, ptr, uint, word, result, word, word)
    user, common = c.windll.user32, c.windll.comctl32
    user.GetSystemMenu.argtypes = (ptr, c.c_int)
    user.GetSystemMenu.restype = ptr
    user.InsertMenuW.argtypes = (ptr, uint, uint, word, c.c_wchar_p)
    common.SetWindowSubclass.argtypes = (ptr, proc, word, word)
    common.RemoveWindowSubclass.argtypes = (ptr, proc, word)
    common.DefSubclassProc.argtypes = (ptr, uint, word, result)
    common.DefSubclassProc.restype = result

    @proc
    def handler(hwnd, message, wparam, lparam, ident, data):
        if message == WM_SYSCOMMAND and (wparam & 0xFFF0) == ABOUT:
            try:
                show_about(form)
            except Exception:
                logging.exception('Cannot show About dialog')
            return 0
        if message == WM_NCDESTROY:
            common.RemoveWindowSubclass(hwnd, handler, ident)
        return common.DefSubclassProc(hwnd, message, wparam, lparam)

    def attach():
        hwnd = form.Handle.ToInt64()
        menu = user.GetSystemMenu(hwnd, False)
        if not menu or not common.SetWindowSubclass(hwnd, handler, ABOUT, 0):
            logging.error('Cannot attach system menu')
            return
        form.about_handler = handler
        if user.InsertMenuW(menu, SC_CLOSE, 0, ABOUT, '关于 Audio Player(&A)'):
            user.InsertMenuW(menu, SC_CLOSE, 0x800, 0, None)

    form.BeginInvoke(Action(attach))
