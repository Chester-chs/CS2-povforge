"""The notification icon shares the WebView2 window's WinForms UI thread."""

from pathlib import Path


def status_text(app, en: bool) -> str:
    """Read the current stage without copying the job log or scanning demo folders."""
    job = app.job
    if job.state == "running":
        if job.stage == "read":
            return "Reading match" if en else "正在读取比赛"
        if job.stage == "record":
            return "Recording" if en else "正在录制"
        return "Making video" if en else "正在制作视频"
    if job.busy:
        return "Finishing up" if en else "正在收尾"
    if getattr(getattr(app, "checker", None), "busy", False):
        return "Checking video" if en else "正在检查成片"
    if job.state == "error":
        return "Recording failed" if en else "录制失败"
    if app.prefs.get("auto_mm"):
        return "Automatic recording on" if en else "官匹自动录制已开启"
    if job.state == "done":
        return "Video ready" if en else "制作完成"
    return "Idle" if en else "空闲"


class Tray:
    def __init__(self, app, form):
        self.app, self.form = app, form
        self.icon = self.menu = self.image = None
        self.exiting = False
        self.available = False

    @property
    def english(self):
        lang = self.app.prefs.get("lang")
        if not lang:
            from System.Globalization import CultureInfo
            lang = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName
        return lang != "zh"

    def attach(self):
        # pywebview has already loaded these .NET assemblies. Never start a
        # second event loop, and do not import a GUI backend in CLI processes.
        import System.Windows.Forms as forms
        from System.Drawing import Icon

        self.forms = forms
        self.image = Icon(str(Path(__file__).with_name("static") / "povforge.ico"),
                          forms.SystemInformation.SmallIconSize)
        self.menu = forms.ContextMenuStrip()
        self.status = self.menu.Items.Add("POVForge")
        self.status.Enabled = False
        self.menu.Items.Add(forms.ToolStripSeparator())
        self.show_item = self.menu.Items.Add("POVForge")
        self.show_item.Click += self.restore
        self.folder_item = self.menu.Items.Add("Videos")
        self.folder_item.Click += self.open_videos
        self.menu.Items.Add(forms.ToolStripSeparator())
        self.exit_item = self.menu.Items.Add("Exit")
        self.exit_item.Click += self.exit
        self.menu.Opening += self.refresh

        self.icon = forms.NotifyIcon()
        self.icon.Icon = self.image
        self.icon.ContextMenuStrip = self.menu
        self.icon.DoubleClick += self.restore
        self.icon.MouseMove += self.refresh_tooltip
        self.refresh()
        self.form.FormClosed += self.dispose
        self.form.FormClosing += self.on_closing
        self.icon.Visible = True
        self.available = True

    def refresh_tooltip(self, *_):
        text = "POVForge · " + status_text(self.app, self.english)
        if self.icon.Text != text:
            self.icon.Text = text

    def refresh(self, *_):
        en = self.english
        self.status.Text = status_text(self.app, en)
        self.show_item.Text = "Open POVForge" if en else "打开 POVForge"
        self.folder_item.Text = "Open video folder" if en else "打开成片文件夹"
        self.exit_item.Text = "Exit POVForge" if en else "退出 POVForge"
        self.refresh_tooltip()

    def on_closing(self, sender, event):
        # Do not intercept shutdown, logoff, updates or an explicit Exit.
        if (not self.available or self.exiting or event.Cancel
                or event.CloseReason != self.forms.CloseReason.UserClosing
                or not self.app.prefs.get("close_to_tray", True)):
            return
        sender.Hide()
        event.Cancel = True

    def restore(self, *_):
        if self.exiting or not self.available:
            return
        self.form.Show()
        states = self.forms.FormWindowState
        if self.form.WindowState == states.Minimized:
            self.form.WindowState = states.Normal
        self.form.Activate()

    def open_videos(self, *_):
        from .server import open_path
        try:
            output = self.app.prefs.get("output")
            if not isinstance(output, (str, Path)) or not str(output).strip():
                raise ValueError("No video folder configured.")
            directory = Path(output).resolve()
            directory.mkdir(parents=True, exist_ok=True)
            open_path(str(directory))
        except (OSError, ValueError, RuntimeError):
            self.restore()
            self.forms.MessageBox.Show(self.form,
                "Check the video folder in Settings." if self.english else "无法打开成片文件夹，请在设置中检查保存位置。",
                "POVForge")

    def exit(self, *_):
        if self.exiting:
            return
        if self.app.busy():
            self.restore()
            self.forms.MessageBox.Show(self.form,
                "Wait for the current task to finish before exiting." if self.english
                else "任务仍在进行，请等任务完成后再退出。", "POVForge")
            return
        self.exiting = True
        self.app.quit()

    def dispose(self, *_):
        self.available = False
        resources = self.icon, self.menu, self.image
        self.icon = self.menu = self.image = None
        for resource in resources:
            if resource is not None:
                try:
                    resource.Dispose()
                except Exception:
                    # The shell can already be gone during logoff. A failed
                    # cleanup must not trigger the browser startup fallback.
                    continue
