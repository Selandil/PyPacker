"""Tkinter 窗口样例：显示文字和按钮，3 秒后自动关闭（方便自检）。"""
import tkinter as tk

root = tk.Tk()
root.title("PyPacker 样例")
root.geometry("380x170")
tk.Label(root, text="打包成功：窗口程序运行正常", font=("Microsoft YaHei UI", 12)).pack(pady=24)
tk.Button(root, text="关闭", width=12, command=root.destroy).pack()
root.after(3000, root.destroy)
root.mainloop()
