#! python3.12
"""双击启动，无需在系统中注册服务。"""
import sys
import tkinter as tk
from tkinter import messagebox

sys.dont_write_bytecode=True
root=tk.Tk()
try:
    from panel import Panel
    app=Panel(root,local="--local" in sys.argv)
except Exception as error:
    root.withdraw()
    messagebox.showerror("离线控制台启动失败",str(error),parent=root)
    root.destroy()
else:
    root.mainloop()
