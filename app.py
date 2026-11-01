"""One switch for the upstream teleport adapter. All game writes require opt-in."""
import argparse
import queue
import struct
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from core import Game


class Panel:
    def __init__(self, root, preview=False):
        self.root, self.game = root, None
        self.preview = preview
        self.pending = queue.Queue()
        root.title('影之刃零 · 无限穿梭符')
        root.geometry('480x350')
        root.resizable(False, False)
        root.configure(bg='#15191f')
        root.protocol('WM_DELETE_WINDOW', self.close)
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('TFrame', background='#15191f')
        style.configure('TLabel', background='#15191f', foreground='#edf0f4', font=('Microsoft YaHei UI', 10))
        style.configure('Title.TLabel', font=('Microsoft YaHei UI', 20, 'bold'))
        style.configure('Muted.TLabel', foreground='#a5afbd')
        style.configure('TButton', font=('Microsoft YaHei UI', 10), padding=9)
        style.configure('TCheckbutton', background='#15191f', foreground='#edf0f4', font=('Microsoft YaHei UI', 14, 'bold'), padding=12)
        style.map('TCheckbutton', background=[('active', '#252c36')], foreground=[('disabled', '#7b8796')])
        body = ttk.Frame(root, padding=24)
        body.pack(fill='both', expand=True)
        ttk.Label(body, text='无限穿梭符', style='Title.TLabel').pack(anchor='w')
        ttk.Label(body, text='影之刃零 · 仅保留传送免消耗', style='Muted.TLabel').pack(anchor='w', pady=(3, 18))
        row = ttk.Frame(body)
        row.pack(fill='x')
        self.connection = tk.StringVar(value='未连接游戏' if not preview else '界面预览 · 不连接游戏')
        ttk.Label(row, textvariable=self.connection, style='Muted.TLabel').pack(side='left')
        self.connect_button = ttk.Button(row, text='连接游戏', command=self.connect)
        self.connect_button.pack(side='right')
        self.enabled = tk.BooleanVar(value=False)
        self.switch = ttk.Checkbutton(body, text='开启无限穿梭符', variable=self.enabled, command=self.toggle)
        self.switch.pack(fill='x', pady=(16, 8))
        self.switch.state(['disabled'])
        self.status = tk.StringVar(value='已关闭')
        ttk.Label(body, textvariable=self.status, wraplength=430).pack(anchor='w')
        ttk.Label(body, text='游戏仍会提示消耗穿行符，正常确认即可。\n仅限已激活目的地，保留原有战斗和剧情限制。', style='Muted.TLabel', wraplength=430, justify='left').pack(anchor='w', pady=(18, 0))
        if preview:
            self.connect_button.state(['disabled'])
        self.timer = root.after(250, self.tick)

    def connect(self):
        if self.preview or self.game:
            return
        self.connection.set('正在校验游戏版本…')
        self.connect_button.state(['disabled'])

        def worker():
            try:
                result = Game()
            except Exception as error:
                result = error
            self.pending.put(result)

        threading.Thread(target=worker, daemon=True).start()

    def toggle(self):
        if not self.game:
            self.enabled.set(False)
            return
        try:
            if self.enabled.get():
                self.status.set(self.game.start_teleport_unlock())
            else:
                self.game.stop_teleport_unlock()
                self.status.set('已关闭，已恢复原有传送行为')
        except Exception as error:
            self.enabled.set(False)
            try:
                self.game.stop_teleport_unlock()
            except Exception as cleanup:
                self.status.set(f'停止失败：{cleanup}；约 3 秒后免消耗保护失效')
            else:
                self.status.set('未启用／已停用')
            messagebox.showerror('无限穿梭符', str(error), parent=self.root)

    def tick(self):
        try:
            result = self.pending.get_nowait()
        except queue.Empty:
            pass
        else:
            if isinstance(result, Exception):
                self.connection.set('连接失败')
                self.status.set(str(result))
                self.connect_button.state(['!disabled'])
            else:
                self.game = result
                self.connection.set('已连接 · 版本校验通过')
                self.connect_button.configure(text='已连接')
                self.switch.state(['!disabled'])
                self.status.set('已关闭，勾选后启用')
        if self.game:
            if not self.game.alive():
                try:
                    self.game.close()
                except Exception as error:
                    self.status.set(str(error))
                else:
                    self.status.set('已关闭，等待重新连接')
                self.game = None
                self.enabled.set(False)
                self.switch.state(['disabled'])
                self.connection.set('游戏已退出')
                self.connect_button.configure(text='连接游戏')
                self.connect_button.state(['!disabled'])
            elif self.enabled.get():
                self.status.set(self.game.pulse_teleport_unlock())
        self.timer = self.root.after(250, self.tick)

    def close(self):
        self.enabled.set(False)
        if self.game:
            try:
                self.game.close()
            except Exception as error:
                self.status.set('已停止心跳，请稍后重试关闭')
                messagebox.showerror('恢复传送入口失败', str(error), parent=self.root)
                return
        self.root.after_cancel(self.timer)
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', action='store_true', help='仅预览界面，不连接游戏')
    args = parser.parse_args()
    root = tk.Tk()
    if not args.preview and (sys.platform != 'win32' or struct.calcsize('P') != 8):
        root.withdraw()
        messagebox.showerror('运行环境', '请在运行游戏的 Windows 64 位电脑上使用。', parent=root)
        root.destroy()
        return
    Panel(root, preview=args.preview)
    root.mainloop()


if __name__ == '__main__':
    main()
