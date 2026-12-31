# -*- coding: utf-8 -*-
"""李工自用计算器V1.0 - Windows 桌面界面（浅色简洁）。"""

import math
import os
import re
import tkinter as tk
from tkinter import filedialog, ttk

import engine
from engine import (
    ConfigStore,
    DEFAULT_HOTKEYS,
    HOTKEY_LABELS,
    HistoryStore,
    MODULES,
    ROD_DEFAULTS,
    ROD_MOUNT_LABEL,
    SECTION_TABLES,
    MATERIAL_DENSITIES,
    STEEL_RHO,
    WEIGHT_KINDS,
    ROD_E,
    ROD_V,
    ROD_MOUNT_K,
    compute_module,
    compute_rod_length,
    compute_rod_manual,
    evaluate_input,
    filter_specs,
    fmt_number,
    get_spec,
    manual_forces,
)
from hotkeys import GlobalHotkeyManager, check_hotkey_conflict, parse_hotkey
from specs import CYLINDER_SPECS

BG = "#F4F6F9"
PANEL = "#FFFFFF"
BORDER = "#D8DEE7"
TEXT = "#1F2937"
MUTED = "#6B7280"
ACCENT = "#2563EB"
ACCENT_LIGHT = "#E8F0FE"
ERROR = "#DC2626"
ERROR_BG = "#FEE2E2"
OK = "#0F766E"
WARN = "#B45309"
FONT = "Microsoft YaHei UI"


def btn(parent, text, cmd, width=None, primary=False, font_size=9):
    return tk.Button(
        parent, text=text, command=cmd, width=width,
        font=(FONT, font_size, "bold" if primary else "normal"),
        bg=ACCENT if primary else PANEL,
        fg="#FFFFFF" if primary else TEXT,
        activebackground="#1D4ED8" if primary else "#EEF2F7",
        activeforeground="#FFFFFF" if primary else TEXT,
        relief="flat", bd=1, highlightbackground=BORDER,
        cursor="hand2", padx=10, pady=5,
    )


class MechCalcApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("李工自用计算器V1.0")
        self.root.geometry("1000x760+120+60")
        self.root.minsize(860, 620)
        self.root.configure(bg=BG)
        try:
            self.root.iconbitmap(default="")
        except Exception:
            pass

        self.cfg = ConfigStore()
        self.hist = HistoryStore()
        self.precision = tk.IntVar(value=self.cfg.data["precision"])
        self.hotkeys = dict(self.cfg.data["hotkeys"])
        self.last_result = ""
        self.active_tab = "formula"
        self.tab_buttons = {}
        self.tab_frames = {}
        self.module_entries = {}
        self.module_errors = {}
        self.module_trees = {}
        self.clear_confirm = False
        self.main_visible = True
        self.mini_visible = False
        self.history_win = None
        self.settings_win = None
        self._mini_drag = None
        self._undo_stacks = {}
        self._undo_prev = {}
        self._undo_lock = False

        # 油缸页状态
        self.spec_id_var = tk.StringVar(value="")
        self.spec_series_var = tk.StringVar(value="全部")
        self.spec_keyword_var = tk.StringVar(value="")
        self.spec_p_var = tk.StringVar(value="16")
        self.spec_combo = None
        self.spec_info = None
        self.rod_entries = {}
        self.rod_msg = None
        self.rod_canvas = None
        self.rod_mode_var = tk.StringVar(value="auto")
        self.rod_manual_entries = {}
        self.weight_section_canvas = None

        self.hotkey_mgr = GlobalHotkeyManager(self._global_hotkey_callback)

        self._build_main()
        self._build_mini()
        self._bind_shortcuts()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.hotkey_mgr.start(self.hotkeys)
        self._select_tab(self.cfg.data.get("last_module", "formula"))
        self.formula_msg.configure(text="示例：1000*120/(π*25)  →  按 π 求值；  2x+3=7  →  x = 2", fg=MUTED)
        self.root.after(400, self._check_hotkey_status)
        self.root.mainloop()

    def _check_hotkey_status(self):
        failed = getattr(self.hotkey_mgr, "failed", {})
        if failed:
            detail = "；".join(f"{HOTKEY_LABELS.get(k, k)} {self.hotkeys.get(k, '')} {v}" for k, v in failed.items())
            self.status_var.set("快捷键未生效：" + detail + "（请在「设置」中修改）")

    # ----------------------------- 主窗口 -----------------------------
    def _build_main(self):
        top = tk.Frame(self.root, bg=PANEL, height=48)
        top.pack(fill="x", side="top")
        top.pack_propagate(False)
        tk.Label(top, text="李工自用计算器V1.0", font=(FONT, 12, "bold"), bg=PANEL, fg=TEXT).pack(side="left", padx=16)
        tk.Label(top, text="工程参数 · 公式 · 方程 · 手册规格", font=(FONT, 9), bg=PANEL, fg=MUTED).pack(side="left")

        right = tk.Frame(top, bg=PANEL)
        right.pack(side="right", padx=12)
        tk.Label(right, text="小数位", font=(FONT, 9), bg=PANEL, fg=MUTED).pack(side="left", padx=(0, 4))
        self.prec_var = tk.StringVar(value=str(self.precision.get()))
        prec = ttk.Combobox(right, values=["2", "3", "4", "6"], width=3, state="readonly",
                            textvariable=self.prec_var)
        prec.pack(side="left", padx=(0, 8))
        prec.bind("<<ComboboxSelected>>", lambda e: self._set_precision(int(prec.get())))
        self.prec_combo = prec
        btn(right, "迷你条", self._switch_to_mini).pack(side="left", padx=3)
        btn(right, "历史", self._toggle_history).pack(side="left", padx=3)
        btn(right, "设置", self._open_settings).pack(side="left", padx=3)

        tabbar = tk.Frame(self.root, bg=PANEL, height=42)
        tabbar.pack(fill="x", side="top")
        tabbar.pack_propagate(False)
        tabs = [("formula", "公式 / 方程")] + [(m["id"], m["name"]) for m in MODULES]
        for tid, label in tabs:
            b = tk.Label(tabbar, text=label, font=(FONT, 10), bg=PANEL, fg=MUTED,
                         cursor="hand2", padx=16, pady=8)
            b.pack(side="left", fill="y")
            b.bind("<Button-1>", lambda e, t=tid: self._select_tab(t))
            self.tab_buttons[tid] = b
        tk.Frame(tabbar, bg=BORDER, height=1).pack(fill="x", side="bottom")

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True)
        self.tab_frames["formula"] = self._build_formula_tab(body)
        self.tab_frames["weight"] = self._build_weight_tab(body)
        self.tab_frames["cylinder"] = self._build_cylinder_tab(body)

        status = tk.Frame(self.root, bg=PANEL, height=26)
        status.pack(fill="x", side="bottom")
        status.pack_propagate(False)
        self.status_var = tk.StringVar(value="就绪  ·  Enter 计算  ·  Esc 清空  ·  Ctrl+H 历史  ·  Ctrl+C 复制结果")
        tk.Label(status, textvariable=self.status_var, font=(FONT, 8), bg=PANEL, fg=MUTED).pack(side="left", padx=12)
        tk.Label(status, text=f"数据目录：{engine.data_dir()}", font=(FONT, 8), bg=PANEL, fg=MUTED).pack(side="right", padx=12)

    def _select_tab(self, tid):
        if tid not in self.tab_frames:
            tid = "formula"
        self.active_tab = tid
        for frame in self.tab_frames.values():
            frame.pack_forget()
        self.tab_frames[tid].pack(fill="both", expand=True, padx=14, pady=12)
        for k, b in self.tab_buttons.items():
            active = k == tid
            b.configure(fg=ACCENT if active else MUTED,
                        font=(FONT, 10, "bold" if active else "normal"),
                        bg=ACCENT_LIGHT if active else PANEL)
        self.cfg.data["last_module"] = tid
        self.cfg.save()

    def _set_precision(self, p):
        self.precision.set(p)
        self.cfg.data["precision"] = p
        self.cfg.save()
        self.status_var.set(f"小数位已设为 {p} 位")

    def _make_scroll_container(self, parent, width=470):
        """给左栏包一层独立垂直滚动，右栏结果始终可见。"""
        wrap = tk.Frame(parent, bg=BG, width=width)
        wrap.pack(side="left", fill="y", padx=(0, 12))
        wrap.pack_propagate(False)
        cv = tk.Canvas(wrap, bg=BG, highlightthickness=0)
        vsb = ttk.Scrollbar(wrap, orient="vertical", command=cv.yview)
        inner = tk.Frame(cv, bg=BG)
        win_id = cv.create_window((0, 0), window=inner, anchor="nw")
        cv.configure(yscrollcommand=vsb.set)
        cv.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfig(win_id, width=e.width))
        cv.bind("<MouseWheel>", lambda e: cv.yview_scroll(int(-1 * (e.delta / 120)), "units"))
        return inner

    def _make_result_tree(self, parent, height=13, expand=True):
        cols = ("name", "value", "unit", "formula")
        tree = ttk.Treeview(parent, columns=cols, show="headings", height=height)
        for c, title, w in zip(cols, ["项目", "数值", "单位", "公式口径 / 数据来源"], [175, 90, 55, 215]):
            tree.heading(c, text=title)
            tree.column(c, width=w, stretch=(c == "formula"),
                        anchor="w" if c in ("name", "formula") else "e")
        style = ttk.Style()
        style.configure("Treeview", font=(FONT, 9), rowheight=26)
        style.configure("Treeview.Heading", font=(FONT, 9, "bold"))
        sb = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=expand, padx=(14, 0), pady=(0, 12))
        sb.pack(side="right", fill="y", pady=(0, 12))
        tree.tag_configure("odd", background="#F8FAFC")
        return tree

    # ------------------------- 公式 / 方程页 -------------------------
    def _build_formula_tab(self, parent):
        frame = tk.Frame(parent, bg=BG)
        card = tk.Frame(frame, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="x")
        tk.Label(card, text="输入算式或方程", font=(FONT, 10, "bold"), bg=PANEL, fg=TEXT).pack(anchor="w", padx=14, pady=(12, 4))
        tk.Label(card, text="支持 π、√、sin/cos/tan、log、幂运算；输入 π 自动按圆周率解析。方程形如 2x+3=7，直接解出 x。",
                 font=(FONT, 8), bg=PANEL, fg=MUTED).pack(anchor="w", padx=14)

        vcmd = (self.root.register(lambda s: self._formula_insert(s)), "%S")
        entry = tk.Entry(card, font=(FONT, 16), bg="#FAFBFD", fg=TEXT, relief="flat",
                         highlightbackground=BORDER, highlightthickness=1,
                         validate="key", validatecommand=vcmd)
        entry.pack(fill="x", padx=14, pady=(10, 4), ipady=9)
        entry.focus_set()
        self.formula_entry = entry
        self._attach_undo(entry)

        self.formula_msg = tk.Label(card, text="示例：1000*120/(π*25)  →  按 π 求值；  2x+3=7  →  x = 2",
                                    font=(FONT, 8), bg=PANEL, fg=MUTED, anchor="w")
        self.formula_msg.pack(fill="x", padx=14, pady=(0, 8))

        quick = tk.Frame(card, bg=PANEL)
        quick.pack(fill="x", padx=14, pady=(0, 12))
        for text, ins in [("π", "π"), ("√(", "√("), ("x²", "^2"), ("sin(", "sin("),
                          ("cos(", "cos("), ("tan(", "tan("), ("log(", "log("),
                          ("x", "x"), ("(", "("), (")", ")"), ("×", "×"), ("÷", "÷")]:
            btn(quick, text, lambda s=ins: self._insert_formula(s), width=5, font_size=9).pack(side="left", padx=2, pady=2)
        btn(quick, "清空", self._clear_formula).pack(side="left", padx=6)
        btn(quick, "计算", self._compute_formula, primary=True).pack(side="right", padx=2)
        entry.bind("<Return>", lambda e: self._compute_formula())
        entry.bind("<Escape>", lambda e: self._clear_formula())

        res_card = tk.Frame(frame, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        res_card.pack(fill="both", expand=True, pady=(12, 0))
        tk.Label(res_card, text="计算结果", font=(FONT, 10, "bold"), bg=PANEL, fg=TEXT).pack(anchor="w", padx=14, pady=(12, 2))
        self.formula_display = tk.Label(res_card, text="—", font=(FONT, 11), bg=PANEL, fg=MUTED, anchor="w")
        self.formula_display.pack(fill="x", padx=14, pady=(2, 6))
        self.formula_result = tk.Label(res_card, text="", font=(FONT, 24, "bold"), bg=PANEL, fg=ACCENT, anchor="w")
        self.formula_result.pack(fill="x", padx=14, pady=(4, 6))
        self.formula_details = tk.Label(res_card, text="", font=(FONT, 9), bg=PANEL, fg=MUTED, anchor="w", justify="left")
        self.formula_details.pack(fill="x", padx=14)
        btn(res_card, "复制结果", self._copy_last_result).pack(anchor="w", padx=14, pady=14)
        return frame

    def _formula_insert(self, chars):
        ok, reason = engine.validate_chars(chars)
        if not ok:
            self.formula_msg.configure(text=reason, fg=ERROR)
            return False
        if self.formula_msg.cget("fg") == ERROR:
            self.formula_msg.configure(text="输入合法", fg=OK)
        return True

    def _insert_formula(self, s):
        e = self.formula_entry
        e.insert(tk.INSERT, s)
        e.focus_set()
        self.formula_msg.configure(text="输入合法", fg=OK)

    def _clear_formula(self):
        self.formula_entry.delete(0, tk.END)
        self.formula_result.configure(text="")
        self.formula_display.configure(text="—")
        self.formula_details.configure(text="")
        self.formula_msg.configure(text="已清空，请输入算式或方程", fg=MUTED)

    def _compute_formula(self):
        raw = self.formula_entry.get().strip()
        if not raw:
            self.formula_msg.configure(text="请先输入算式或方程", fg=ERROR)
            return
        res = evaluate_input(raw, self.precision.get())
        if not res["ok"]:
            msg = res.get("error") or "无法计算"
            self.formula_msg.configure(text=msg, fg=ERROR)
            if res.get("display"):
                self.formula_display.configure(text=res["display"])
            self.formula_result.configure(text="")
            self.formula_details.configure(text="")
            self.status_var.set("输入有误：" + msg)
            return
        self.formula_msg.configure(text="计算完成", fg=OK)
        self.formula_display.configure(text=res["display"])
        self.formula_result.configure(text=res["result"])
        self.formula_details.configure(text="\n".join(res.get("details", [])))
        self.last_result = res["result"]
        self.hist.add("方程" if res["kind"] == "equation" else "公式", raw, res["result"])
        self.status_var.set(f"已计算并记入历史：{raw} = {res['result']}")
        if self.history_win and self.history_win.winfo_exists():
            self._refresh_history()

    # ------------------------- 通用字段构建 --------------------------
    def _add_field_row(self, form, label, unit="", tip="", default="", numeric=True, width=14):
        row_f = tk.Frame(form, bg=PANEL)
        num_vcmd = (self.root.register(lambda s: bool(re.fullmatch(r"[0-9.\-+]*", s))), "%S")
        tk.Label(row_f, text=label, font=(FONT, 9), bg=PANEL, fg=TEXT, width=18, anchor="w").pack(side="left")
        e = tk.Entry(row_f, font=(FONT, 10), bg="#FAFBFD", fg=TEXT, relief="flat",
                     highlightbackground=BORDER, highlightthickness=1, width=width)
        if default:
            e.insert(0, default)
        if numeric:
            e.configure(validate="key", validatecommand=num_vcmd)
        self._attach_undo(e)
        e.pack(side="left", padx=4, ipady=4)
        if unit:
            tk.Label(row_f, text=unit, font=(FONT, 8), bg=PANEL, fg=MUTED, width=7, anchor="w").pack(side="left")
        if tip:
            tk.Label(row_f, text=tip, font=(FONT, 7), bg=PANEL, fg="#9CA3AF", anchor="w").pack(side="left", fill="x", expand=True)
        return row_f, e

    def _add_choice_row(self, form, label, options, width=20):
        row_f = tk.Frame(form, bg=PANEL)
        tk.Label(row_f, text=label, font=(FONT, 9), bg=PANEL, fg=TEXT, width=18, anchor="w").pack(side="left")
        cb = ttk.Combobox(row_f, values=options, state="readonly", width=width)
        cb.set(options[0])
        cb.pack(side="left", padx=4)
        return row_f, cb

    def _fill_tree(self, tree, rows):
        tree.delete(*tree.get_children())
        for i, r in enumerate(rows):
            tree.insert("", tk.END, values=(r["name"], r["value"], r["unit"], r["formula"]),
                        tags=("odd",) if i % 2 else ())

    # ------------------------- 重量计算页 ---------------------------
    def _build_weight_tab(self, parent):
        frame = tk.Frame(parent, bg=BG)
        inner = self._make_scroll_container(frame, 470)
        left = tk.Frame(inner, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        left.pack(fill="x")
        tk.Label(left, text="重量计算参数", font=(FONT, 10, "bold"), bg=PANEL, fg=TEXT).pack(anchor="w", padx=14, pady=(12, 8))

        form = tk.Frame(left, bg=PANEL)
        form.pack(fill="both", expand=True, padx=14)
        entries = {}
        rows_widget = {}

        # 计算类型
        r, cb = self._add_choice_row(form, "计算类型", WEIGHT_KINDS, width=18)
        r.pack(fill="x", pady=4)
        entries["kind"] = cb
        self.weight_kind_cb = cb

        # 常用材料 + 同行密度框（选材料自动填，直接改即自定义）
        row_mat = tk.Frame(form, bg=PANEL)
        tk.Label(row_mat, text="常用材料", font=(FONT, 9), bg=PANEL, fg=TEXT, width=18, anchor="w").pack(side="left")
        cb_mat = ttk.Combobox(row_mat, values=list(MATERIAL_DENSITIES.keys()) + ["自定义"], state="readonly", width=12)
        cb_mat.set("碳钢")
        cb_mat.pack(side="left", padx=4)
        tk.Label(row_mat, text="密度 ρ", font=(FONT, 9), bg=PANEL, fg=TEXT).pack(side="left", padx=(8, 2))
        e_rho = tk.Entry(row_mat, font=(FONT, 10), width=8, bg="#FAFBFD", fg=TEXT, relief="flat",
                         highlightbackground=BORDER, highlightthickness=1,
                         validate="key", validatecommand=(self.root.register(lambda s: bool(re.fullmatch(r"[0-9.]*", s))), "%S"))
        e_rho.insert(0, str(MATERIAL_DENSITIES["碳钢"]))
        self._attach_undo(e_rho)
        e_rho.pack(side="left", ipady=4)
        tk.Label(row_mat, text="g/cm³", font=(FONT, 8), bg=PANEL, fg=MUTED).pack(side="left", padx=3)
        row_mat.pack(fill="x", pady=4)
        self.weight_mat_cb = cb_mat
        entries["rho"] = e_rho

        def on_material(*_):
            rho = MATERIAL_DENSITIES.get(cb_mat.get())
            if rho is not None:
                e_rho.delete(0, tk.END)
                e_rho.insert(0, str(rho))

        def on_rho_key(*_):
            raw = e_rho.get().strip()
            for name, val in MATERIAL_DENSITIES.items():
                if raw == str(val):
                    cb_mat.set(name)
                    return
            cb_mat.set("自定义")

        cb_mat.bind("<<ComboboxSelected>>", on_material)
        e_rho.bind("<KeyRelease>", on_rho_key)

        # 小截面示意图
        sec_box = tk.Frame(form, bg="#FAFBFD", highlightbackground=BORDER, highlightthickness=1)
        self.weight_sec_title = tk.Label(sec_box, text="截面示意：板材", font=(FONT, 8, "bold"),
                                         bg="#FAFBFD", fg=MUTED, anchor="w")
        self.weight_sec_title.pack(fill="x", padx=8, pady=(4, 0))
        self.weight_section_canvas = tk.Canvas(sec_box, width=420, height=112, bg="#FAFBFD", highlightthickness=0)
        self.weight_section_canvas.pack(padx=6, pady=(0, 4))
        sec_box.pack(fill="x", pady=6)

        def spec_def(key, label, unit, default, tip):
            rf, e = self._add_field_row(form, label, unit, tip, default)
            rows_widget[key] = rf
            entries[key] = e
            return rf, e

        spec_def("L", "长度 L", "mm", "1000", "")
        spec_def("W", "宽度 W", "mm", "500", "板材宽")
        spec_def("H", "厚度 H", "mm", "20", "板材厚")
        spec_def("D", "直径 / 外径 D", "mm", "89", "圆钢/圆管")
        spec_def("t", "壁厚 t", "mm", "2.5", "管件壁厚")
        spec_def("B", "方管/矩形管宽 B", "mm", "120", "方管B/矩管b1")
        spec_def("b", "矩形管高 b", "mm", "80", "仅矩形管b2")
        spec_def("n", "数量", "件", "1", "总重=单重×数量")

        # 型材类别 + 规格（查表）
        rf, cb_group = self._add_choice_row(form, "型材类别", list(SECTION_TABLES.keys()), width=22)
        rows_widget["sec_group"] = rf
        entries["sec_group"] = cb_group
        rf2, cb_spec = self._add_choice_row(form, "型材规格", list(SECTION_TABLES[list(SECTION_TABLES.keys())[0]].keys()), width=22)
        rows_widget["sec_spec"] = rf2
        entries["sec_spec"] = cb_spec
        self.weight_sec_group = cb_group
        self.weight_sec_spec = cb_spec

        def refresh_specs(*_):
            group = cb_group.get()
            opts = list(SECTION_TABLES.get(group, {}).keys())
            cb_spec["values"] = opts
            if opts and cb_spec.get() not in opts:
                cb_spec.set(opts[0])

        cb_group.bind("<<ComboboxSelected>>", lambda e: (refresh_specs(), self._draw_weight_section(cb.get(), cb_group.get())))

        def apply_kind(*_):
            kind = cb.get()
            visible = {
                "板材": ["L", "W", "H", "n"],
                "圆钢": ["L", "D", "n"],
                "圆管": ["L", "D", "t", "n"],
                "方管": ["L", "B", "t", "n"],
                "矩形管": ["L", "B", "b", "t", "n"],
                "型材查表": ["L", "n", "sec_group", "sec_spec"],
            }.get(kind, ["L", "n"])
            for key, rf in rows_widget.items():
                rf.pack(fill="x", pady=4) if key in visible else rf.pack_forget()
            err_lbl = self.module_errors.get("weight")
            if err_lbl is not None:
                err_lbl.configure(text="")
            refresh_specs()
            self._draw_weight_section(kind, cb_group.get())

        cb.bind("<<ComboboxSelected>>", apply_kind)
        self.weight_apply_kind = apply_kind
        apply_kind()

        self.module_entries["weight"] = entries
        err = tk.Label(left, text="", font=(FONT, 8), bg=PANEL, fg=ERROR, anchor="w", wraplength=420, justify="left")
        err.pack(fill="x", padx=14, pady=(6, 4))
        self.module_errors["weight"] = err

        bar = tk.Frame(left, bg=PANEL)
        bar.pack(fill="x", padx=14, pady=(0, 14))
        btn(bar, "计算", lambda: self._compute_module(engine.MODULES[0]), primary=True).pack(side="left")
        btn(bar, "恢复默认", lambda: self._reset_module(engine.MODULES[0])).pack(side="left", padx=6)
        btn(bar, "复制结果", lambda: self._copy_module("weight")).pack(side="right")

        right = tk.Frame(frame, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        right.pack(side="left", fill="both", expand=True)
        tk.Label(right, text="计算结果", font=(FONT, 10, "bold"), bg=PANEL, fg=TEXT).pack(anchor="w", padx=14, pady=(12, 4))
        tk.Label(right, text="自填方/矩/圆管按直角截面近似（未计圆角）；型钢查表为 GB/T 706 / GB/T 6728 参考值，准确值以国标或质保书为准。",
                 font=(FONT, 8), bg=PANEL, fg=MUTED, anchor="w", wraplength=440, justify="left").pack(fill="x", padx=14, pady=(0, 6))
        tree = self._make_result_tree(right, height=13)
        self.module_trees["weight"] = tree
        return frame

    def _draw_weight_section(self, kind, group=""):
        """在重量页绘制带尺寸标注的小截面示意图。"""
        cv = self.weight_section_canvas
        if cv is None:
            return
        cv.delete("all")
        line = "#334155"
        fill = "#DCE3EC"
        dim = "#64748B"
        shape = kind
        if kind == "型材查表":
            shape = "角钢" if "角钢" in group else ("槽钢" if "槽钢" in group else ("工字钢" if "工字钢" in group else "方管"))
        self.weight_sec_title.configure(text=f"截面示意：{group if kind == '型材查表' else kind}")
        cx, cy = 150, 56
        if shape == "板材":
            cv.create_rectangle(60, 38, 240, 74, fill=fill, outline=line, width=2)
            cv.create_line(60, 28, 240, 28, fill=dim, width=1)
            cv.create_text(150, 20, text="L", font=(FONT, 8), fill=dim)
            cv.create_line(250, 38, 250, 74, fill=dim, width=1)
            cv.create_text(262, 56, text="W", font=(FONT, 8), fill=dim)
            cv.create_text(150, 86, text="厚度 H", font=(FONT, 8), fill=dim)
        elif shape in ("圆钢", "圆管"):
            cv.create_oval(cx - 38, cy - 38, cx + 38, cy + 38, fill=fill, outline=line, width=2)
            if shape == "圆管":
                cv.create_oval(cx - 27, cy - 27, cx + 27, cy + 27, fill="#FAFBFD", outline=line, width=2)
                cv.create_line(cx + 27, cy - 27, cx + 38, cy - 38, fill=dim, width=1)
                cv.create_text(cx + 54, cy - 36, text="t", font=(FONT, 8), fill=dim)
            cv.create_line(cx - 38, cy, cx + 38, cy, fill=dim, width=1, dash=(3, 3))
            cv.create_line(cx, cy - 38, cx, cy + 38, fill=dim, width=1, dash=(3, 3))
            cv.create_text(cx + 50, cy + 30, text="D" if shape == "圆钢" else "外径 D", font=(FONT, 8), fill=dim)
        elif shape in ("方管", "矩形管"):
            w, h = (74, 40) if shape == "矩形管" else (52, 52)
            t = 9
            cv.create_rectangle(cx - w, cy - h, cx + w, cy + h, fill=fill, outline=line, width=2)
            cv.create_rectangle(cx - w + t, cy - h + t, cx + w - t, cy + h - t, fill="#FAFBFD", outline=line, width=2)
            cv.create_text(cx, cy - h - 12, text="B" if shape == "方管" else "B (b1)", font=(FONT, 8), fill=dim)
            cv.create_text(cx + w + 18, cy, text="b2" if shape == "矩形管" else "B", font=(FONT, 8), fill=dim)
            cv.create_text(cx + w + 14, cy - h + 6, text="t", font=(FONT, 8), fill=dim)
        elif shape == "角钢":
            cv.create_polygon(105, 20, 123, 20, 123, 82, 195, 82, 195, 100, 105, 100,
                              fill=fill, outline=line, width=2)
            cv.create_text(112, 12, text="d", font=(FONT, 8), fill=dim)
            cv.create_text(205, 90, text="b", font=(FONT, 8), fill=dim)
        elif shape == "槽钢":
            cv.create_polygon(108, 18, 126, 18, 126, 80, 192, 80, 192, 98, 108, 98,
                              fill=fill, outline=line, width=2)
            cv.create_text(100, 58, text="h", font=(FONT, 8), fill=dim)
            cv.create_text(160, 10, text="b", font=(FONT, 8), fill=dim)
            cv.create_text(200, 90, text="d", font=(FONT, 8), fill=dim)
        elif shape == "工字钢":
            cv.create_polygon(96, 18, 204, 18, 204, 32, 158, 32, 158, 84, 204, 84, 204, 98,
                              96, 98, 96, 84, 142, 84, 142, 32, 96, 32, fill=fill, outline=line, width=2)
            cv.create_text(86, 58, text="h", font=(FONT, 8), fill=dim)
            cv.create_text(150, 10, text="b", font=(FONT, 8), fill=dim)
            cv.create_text(212, 58, text="tw / t", font=(FONT, 8), fill=dim)
        cv.create_text(390, 96, text="示意，非按比例", font=(FONT, 7), fill="#9CA3AF", anchor="e")

    # ------------------------- 油缸页 --------------------------------
    def _build_cylinder_tab(self, parent):
        frame = tk.Frame(parent, bg=BG)
        inner = self._make_scroll_container(frame, 470)
        left = tk.Frame(inner, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        left.pack(fill="x")

        # 1) 手册规格选择区
        scard = tk.Frame(left, bg=PANEL)
        scard.pack(fill="x", padx=14, pady=(12, 8))
        tk.Label(scard, text="手册规格选择（HSG / UY / 力士乐 CDH1）", font=(FONT, 10, "bold"), bg=PANEL, fg=TEXT).pack(anchor="w")

        series_row = tk.Frame(scard, bg=PANEL)
        series_row.pack(fill="x", pady=(6, 2))
        tk.Label(series_row, text="系列", font=(FONT, 9), bg=PANEL, fg=TEXT, width=6, anchor="w").pack(side="left")
        cb_series = ttk.Combobox(series_row, textvariable=self.spec_series_var,
                                 values=["全部", "HSG 工程用", "UY 冶金", "力士乐 CDH1"], state="readonly", width=14)
        cb_series.pack(side="left", padx=4)
        tk.Label(series_row, text="检索", font=(FONT, 9), bg=PANEL, fg=TEXT, width=6, anchor="w").pack(side="left", padx=(8, 0))
        e_key = tk.Entry(series_row, textvariable=self.spec_keyword_var, font=(FONT, 9), width=10,
                         bg="#FAFBFD", relief="flat", highlightbackground=BORDER, highlightthickness=1)
        e_key.pack(side="left", padx=4, ipady=3)

        spec_row = tk.Frame(scard, bg=PANEL)
        spec_row.pack(fill="x", pady=3)
        tk.Label(spec_row, text="规格", font=(FONT, 9), bg=PANEL, fg=TEXT, width=6, anchor="w").pack(side="left")
        self.spec_combo = ttk.Combobox(spec_row, textvariable=self.spec_id_var, state="readonly", width=34)
        self.spec_combo.pack(side="left", padx=4, fill="x", expand=True)
        btn(spec_row, "回填", self._apply_selected_spec, primary=True).pack(side="left", padx=4)

        p_row = tk.Frame(scard, bg=PANEL)
        p_row.pack(fill="x", pady=3)
        tk.Label(p_row, text="对照压力 p", font=(FONT, 9), bg=PANEL, fg=TEXT, width=8, anchor="w").pack(side="left")
        cb_p = ttk.Combobox(p_row, textvariable=self.spec_p_var,
                            values=["10", "12.5", "16", "21", "25"], state="normal", width=10)
        cb_p.configure(validate="key", validatecommand=(self.root.register(lambda s: bool(re.fullmatch(r"[0-9.]*", s))), "%S"))
        cb_p.pack(side="left", padx=4)
        tk.Label(p_row, text="MPa（可选 5 档或自定义，回填时同步系统压力）", font=(FONT, 7), bg=PANEL, fg=MUTED).pack(side="left")

        self.spec_info = tk.Label(scard, text="选择规格后点「回填」，自动填入 D / d / p 并显示手册理论值。",
                                  font=(FONT, 8), bg=PANEL, fg=MUTED, anchor="w", justify="left", wraplength=430)
        self.spec_info.pack(fill="x", pady=(4, 2))

        def refresh_spec_list(*_):
            items = filter_specs(self.spec_series_var.get(), self.spec_keyword_var.get())
            labels = [f"{s['id']}  D{s['D']}/d{s['d']}  φ={s['phi']}" for s in items]
            self._spec_list = items
            self.spec_combo["values"] = labels
            if labels:
                cur = self.spec_id_var.get()
                if cur in [s["id"] for s in items]:
                    idx = [s["id"] for s in items].index(cur)
                    self.spec_combo.current(idx)
                else:
                    self.spec_combo.current(0)
            else:
                self.spec_id_var.set("")

        cb_series.bind("<<ComboboxSelected>>", lambda e: refresh_spec_list())
        e_key.bind("<KeyRelease>", lambda e: refresh_spec_list())
        refresh_spec_list()

        tk.Frame(left, bg=BORDER, height=1).pack(fill="x", padx=14, pady=6)

        # 2) 参数设置区
        tk.Label(left, text="油缸参数", font=(FONT, 10, "bold"), bg=PANEL, fg=TEXT).pack(anchor="w", padx=14)
        module = engine.MODULES[1]
        form = tk.Frame(left, bg=PANEL)
        form.pack(fill="both", expand=True, padx=14)
        entries = {}
        for key, label, unit, default, tip in module["fields"]:
            rf, e = self._add_field_row(form, label, unit, tip, default)
            rf.pack(fill="x", pady=4)
            entries[key] = e
        self.module_entries["cylinder"] = entries

        err = tk.Label(left, text="", font=(FONT, 8), bg=PANEL, fg=ERROR, anchor="w", wraplength=420, justify="left")
        err.pack(fill="x", padx=14, pady=(6, 4))
        self.module_errors["cylinder"] = err

        bar = tk.Frame(left, bg=PANEL)
        bar.pack(fill="x", padx=14, pady=(0, 14))
        btn(bar, "计算", lambda: self._compute_module(module), primary=True).pack(side="left")
        btn(bar, "恢复默认", lambda: self._reset_module(module)).pack(side="left", padx=6)
        btn(bar, "复制结果", lambda: self._copy_module("cylinder")).pack(side="right")

        # 右栏：上结果、下杆长校核，整体可垂直滚动，避免手工计算区被裁
        right_wrap = tk.Frame(frame, bg=BG)
        right_wrap.pack(side="left", fill="both", expand=True)
        rcv = tk.Canvas(right_wrap, bg=BG, highlightthickness=0)
        rsb = ttk.Scrollbar(right_wrap, orient="vertical", command=rcv.yview)
        right = tk.Frame(rcv, bg=BG)
        rwin = rcv.create_window((0, 0), window=right, anchor="nw")
        rcv.configure(yscrollcommand=rsb.set)
        rcv.pack(side="left", fill="both", expand=True)
        rsb.pack(side="right", fill="y")
        right.bind("<Configure>", lambda e: rcv.configure(scrollregion=rcv.bbox("all")))
        rcv.bind("<Configure>", lambda e: rcv.itemconfig(rwin, width=e.width))
        rcv.bind("<MouseWheel>", lambda e: rcv.yview_scroll(int(-1 * (e.delta / 120)), "units"))

        res_card = tk.Frame(right, bg=PANEL, highlightbackground=BORDER, highlightthickness=1, height=230)
        res_card.pack(fill="x", pady=(0, 8))
        res_card.pack_propagate(False)
        tk.Label(res_card, text="油缸计算结果（16 项，可滚动查看）", font=(FONT, 10, "bold"),
                 bg=PANEL, fg=TEXT).pack(anchor="w", padx=14, pady=(8, 4))
        tree = self._make_result_tree(res_card, height=6, expand=True)
        self.module_trees["cylinder"] = tree

        # 3) 活塞杆允许伸出长度校核（公式排版 + 自动反算 / 手工计算双模式）
        self._build_rod_section(right)

        def _bind_wheel(w):
            w.bind("<MouseWheel>", lambda e: rcv.yview_scroll(int(-1 * (e.delta / 120)), "units"))
            for c in w.winfo_children():
                _bind_wheel(c)
        _bind_wheel(right)
        return frame

    # ------------------------- 杆长校核：公式排版组件 --------------------------
    def _paint_bg(self, widget, bg):
        try:
            widget.configure(bg=bg)
        except Exception:
            pass
        for ch in widget.winfo_children():
            self._paint_bg(ch, bg)

    def _math_txt(self, parent, text, size=11, bold=False, bg=PANEL, color=TEXT):
        return tk.Label(parent, text=text, font=("Times New Roman", size, "bold" if bold else "normal"),
                        bg=bg, fg=color)

    def _frac(self, parent, num, den, bg, size=11, active=False):
        """绘制紧凑的上下分式（分子 / 横线 / 分母）；支持内嵌输入参数块。"""
        color = ACCENT if active else TEXT
        cv = tk.Canvas(parent, width=20, height=20, bg=bg, highlightthickness=0)

        def build(part):
            f = tk.Frame(cv, bg=bg)
            if isinstance(part, str):
                self._math_txt(f, part, size=size, bold=active, bg=bg, color=color).pack(side="left", padx=2)
            else:
                part(f)
            return f

        nf, df = build(num), build(den)
        cv.update_idletasks()
        w = max(nf.winfo_reqwidth(), df.winfo_reqwidth()) + 10
        h1, h2 = nf.winfo_reqheight(), df.winfo_reqheight()
        cv.configure(width=w, height=h1 + h2 + 8)
        mid = h1 + 4
        cv.create_window(w // 2, h1 // 2 + 1, window=nf, anchor="center")
        cv.create_line(4, mid, w - 4, mid, fill=ACCENT if active else "#94A3B8", width=2)
        cv.create_window(w // 2, mid + 3 + h2 // 2, window=df, anchor="center")
        return cv

    def _pin_entry(self, parent, key, width=6, prefix="", suffix="", default="",
                   bg="#FFFFFF", store=None, num_only=True):
        """公式中的可编辑参数小块。"""
        store = store if store is not None else self.rod_manual_entries
        f = tk.Frame(parent, bg=bg, highlightbackground="#C7D2E0", highlightthickness=1, padx=3, pady=1)
        if prefix:
            self._math_txt(f, prefix, size=9, bg=bg, color="#4B5563").pack(side="left")
        pattern = r"[0-9.eE\-+]*" if num_only else r"[0-9.\-+]*"
        e = tk.Entry(f, font=(FONT, 8), width=width, bg="#FFFFFF", fg=TEXT, relief="flat", bd=0,
                     justify="right",
                     validate="key", validatecommand=(self.root.register(lambda s: bool(re.fullmatch(pattern, s))), "%S"))
        e.insert(0, default)
        self._attach_undo(e)
        e.pack(side="left", padx=1)
        if suffix:
            tk.Label(f, text=suffix, font=(FONT, 7), bg=bg, fg=MUTED).pack(side="left", padx=1)
        store[key] = e
        return f

    def _build_rod_section(self, parent):
        rcard = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        rcard.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        head = tk.Frame(rcard, bg=PANEL)
        head.pack(fill="x", padx=14, pady=(10, 4))
        tk.Label(head, text="活塞杆允许伸出长度校核", font=(FONT, 11, "bold"), bg=PANEL, fg=TEXT).pack(side="left")
        tk.Label(head, text="力士乐弯曲计算 · 铰接导向", font=(FONT, 8), bg="#F3F5F9", fg=MUTED,
                 highlightbackground="#E5E9F0", highlightthickness=1, padx=7, pady=2).pack(side="right")

        # 常显公式区：按手册做成上下分式
        fbox = tk.Frame(rcard, bg="#F5F8FF", highlightbackground="#D5E3FF", highlightthickness=1)
        fbox.pack(fill="x", padx=14, pady=(0, 4))
        tk.Label(fbox, text="弯曲计算公式（v = 3.5）", font=(FONT, 9, "bold"), bg="#F5F8FF",
                 fg="#4B62A8", anchor="w").pack(fill="x", padx=10, pady=(7, 4))

        self.rod_hero_rows = []

        def hero_row(idx, name, num, den, cond):
            row = tk.Frame(fbox, bg="#F5F8FF")
            row.pack(fill="x", padx=4, pady=2)
            badge = tk.Label(row, text=idx, font=(FONT, 8, "bold"), bg="#DCE8FF", fg="#1E40AF", width=2)
            badge.pack(side="left", padx=(4, 6))
            tk.Label(row, text=name, font=(FONT, 8), bg="#F5F8FF", fg=MUTED, width=15, anchor="w").pack(side="left")
            self._math_txt(row, "F =", size=11, bold=True, bg="#F5F8FF").pack(side="left", padx=(0, 4))
            self._frac(row, num, den, "#F5F8FF", size=11).pack(side="left")
            pill = tk.Label(row, text=cond, font=(FONT, 7), bg="#FFFFFF", fg="#4B62A8",
                            highlightbackground="#D5E3FF", highlightthickness=1, padx=5)
            pill.pack(side="right", padx=6)
            self.rod_hero_rows.append((row, badge, pill, cond))

        hero_row("1", "欧拉 Euler", "π² · E · I", "v · Lₖ²", "如果 λ > λg")
        hero_row("2", "提特玛亚 Tetmajer", "d² · π · (335 − 0.62·λ)", "4 · v", "如果 λ ≤ λg")
        tk.Label(fbox, text="λ = 4·Lₖ/d     λg = π√(E/(0.8·Rₑ))     I = πd⁴/64 ≈ 0.0491·d⁴ mm⁴     E = 2.1×10⁵ N/mm²（钢）",
                 font=("Times New Roman", 8), bg="#F5F8FF", fg=MUTED, anchor="w").pack(fill="x", padx=10, pady=(4, 6))

        mode_row = tk.Frame(rcard, bg=PANEL, padx=14)
        mode_row.pack(fill="x", pady=(10, 2))
        tk.Radiobutton(mode_row, text="自动反算（F → 允许长度）", variable=self.rod_mode_var, value="auto",
                       command=self._switch_rod_mode, font=(FONT, 9), bg=PANEL, fg=TEXT,
                       activebackground=PANEL, selectcolor="#FFFFFF").pack(side="left", padx=(0, 18))
        tk.Radiobutton(mode_row, text="手工计算（按公式填参数）", variable=self.rod_mode_var, value="manual",
                       command=self._switch_rod_mode, font=(FONT, 9), bg=PANEL, fg=TEXT,
                       activebackground=PANEL, selectcolor="#FFFFFF").pack(side="left")

        # --- 自动反算区 ---
        auto_area = tk.Frame(rcard, bg=PANEL)
        auto_area.pack(fill="both", expand=True)
        self.rod_auto_area = auto_area
        tiles = tk.Frame(auto_area, bg=PANEL, padx=14)
        tiles.pack(fill="x", pady=(6, 4))
        self.rod_entries = {}
        for key, label, unit, default in [
            ("d", "杆径 d", "mm", ROD_DEFAULTS["d"]),
            ("F", "校核推力 F", "kN", ROD_DEFAULTS["F"]),
            ("Re", "屈服强度 Rₑ", "MPa", ROD_DEFAULTS["Re"]),
        ]:
            tile = tk.Frame(tiles, bg="#FAFBFD", highlightbackground=BORDER, highlightthickness=1)
            tile.pack(side="left", fill="x", expand=True, padx=(0, 8))
            tk.Label(tile, text=label, font=(FONT, 8), bg="#FAFBFD", fg=MUTED, anchor="w").pack(fill="x", padx=8, pady=(6, 3))
            line = tk.Frame(tile, bg="#FAFBFD")
            line.pack(fill="x", padx=8, pady=(0, 7))
            e = tk.Entry(line, font=(FONT, 11), width=7, bg="#FFFFFF", fg=TEXT, relief="flat",
                         highlightbackground=BORDER, highlightthickness=1,
                         validate="key", validatecommand=(self.root.register(lambda s: bool(re.fullmatch(r"[0-9.\-+]*", s))), "%S"))
            e.insert(0, default)
            self._attach_undo(e)
            e.pack(side="left", ipady=3)
            tk.Label(line, text=unit, font=(FONT, 8), bg="#FAFBFD", fg=MUTED).pack(side="left", padx=4)
            self.rod_entries[key] = e

        mrow = tk.Frame(auto_area, bg=PANEL, padx=14)
        mrow.pack(fill="x", pady=(6, 4))
        left_m = tk.Frame(mrow, bg=PANEL)
        left_m.pack(side="left", fill="y")
        msel = tk.Frame(left_m, bg=PANEL)
        msel.pack(anchor="w", pady=(0, 6))
        tk.Label(msel, text="安装方式", font=(FONT, 8), bg=PANEL, fg=MUTED).pack(side="left", padx=(0, 4))
        cb_mount = ttk.Combobox(msel, values=["A", "B", "C"], state="readonly", width=5)
        cb_mount.set(ROD_DEFAULTS["mount"])
        cb_mount.pack(side="left")
        self.rod_entries["mount"] = cb_mount
        abar = tk.Frame(left_m, bg=PANEL)
        abar.pack(anchor="w")
        btn(abar, "取当前F推", self._sync_rod_force, font_size=8).pack(side="left")
        btn(abar, "计算允许长度", self._compute_rod, primary=True, font_size=9).pack(side="left", padx=6)

        self.rod_canvas = tk.Canvas(mrow, width=154, height=64, bg="#FAFBFD",
                                    highlightbackground=BORDER, highlightthickness=1)
        self.rod_canvas.pack(side="right", padx=(8, 0))
        cb_mount.bind("<<ComboboxSelected>>", lambda e: self._draw_mount_diagram(cb_mount.get()))
        self._draw_mount_diagram(cb_mount.get())

        banner = tk.Frame(auto_area, bg="#F0FAF7", highlightbackground="#BFE3DC", highlightthickness=1)
        banner.pack(fill="x", padx=14, pady=(4, 6))
        self.rod_result_main = tk.Label(banner, text="允许伸出长度 L = — mm", font=(FONT, 11, "bold"),
                                        bg="#F0FAF7", fg=OK, anchor="w")
        self.rod_result_main.pack(fill="x", padx=10, pady=(7, 2))
        self.rod_msg = tk.Label(banner, text="设置 d、F、Rₑ 与安装方式后点「计算允许长度」。",
                                font=(FONT, 8), bg="#F0FAF7", fg=MUTED, anchor="w", justify="left", wraplength=460)
        self.rod_msg.pack(fill="x", padx=10, pady=(0, 7))
        tk.Label(auto_area, text="说明：Rₑ 默认 355 MPa（与资料常数隐含值 ≈353 MPa 自洽）；超出 300~420 MPa 会提示公式适用性。",
                 font=(FONT, 8), bg=PANEL, fg=MUTED, anchor="w", justify="left", wraplength=470).pack(fill="x", padx=14, pady=(0, 12))

        # --- 手工计算区：按公式排版，参数直接嵌在公式里 ---
        man_area = tk.Frame(rcard, bg=PANEL)
        self.rod_manual_area = man_area
        self.rod_manual_entries = {}
        self._rod_lambda_touched = False

        dir_row = tk.Frame(man_area, bg=PANEL, padx=14)
        dir_row.pack(fill="x", pady=(6, 4))
        tk.Label(dir_row, text="计算方向", font=(FONT, 8), bg=PANEL, fg=MUTED).pack(side="left", padx=(0, 4))
        cb_dir = ttk.Combobox(dir_row, values=["已知 F 求 L_K / L", "已知 L_K 求 F"], state="readonly", width=17)
        cb_dir.set("已知 F 求 L_K / L")
        cb_dir.pack(side="left")
        cb_dir.bind("<<ComboboxSelected>>", lambda e: self._update_manual_fields())
        self.rod_manual_entries["mode"] = cb_dir
        self._pin_entry(dir_row, "F", width=8, prefix="推力 F", suffix="kN", default=ROD_DEFAULTS["F"], bg=PANEL).pack(side="left", padx=(14, 0))

        # 两条公式卡片
        self.rod_eq_cards = []
        card_bg = "#FAFBFD"

        def eq_card(idx, name, cond, num, den):
            card = tk.Frame(man_area, bg=card_bg, highlightbackground=BORDER, highlightthickness=1)
            card.pack(fill="x", padx=14, pady=(0, 6))
            bar = tk.Frame(card, bg="#CBD5E1", width=3)
            bar.pack(side="left", fill="y")
            inner = tk.Frame(card, bg=card_bg)
            inner.pack(side="left", fill="both", expand=True)
            h = tk.Frame(inner, bg=card_bg)
            h.pack(fill="x", padx=10, pady=(6, 4))
            tk.Label(h, text=f"{idx} {name}", font=(FONT, 9, "bold"), bg=card_bg, fg=TEXT).pack(side="left")
            cl = tk.Label(h, text=f"条件：{cond}", font=(FONT, 8), bg=card_bg, fg=MUTED)
            cl.pack(side="right")
            line = tk.Frame(inner, bg=card_bg)
            line.pack(anchor="center", pady=(0, 5))
            self._math_txt(line, "F =", size=12, bold=True, bg=card_bg).pack(side="left", padx=(0, 6))
            self._frac(line, num, den, card_bg, size=11).pack(side="left")
            cline = tk.Frame(inner, bg=card_bg)
            cline.pack(fill="x", padx=10, pady=(0, 6))
            tag = tk.Label(cline, text="未选分支", font=(FONT, 7), bg="#F1F3F6", fg=MUTED, padx=5, pady=1)
            tag.pack(side="left", padx=(0, 6))
            tk.Label(cline, text="代入：", font=(FONT, 8), bg=card_bg, fg=MUTED).pack(side="left")
            sub = tk.Label(cline, text="—", font=("Times New Roman", 8), bg=card_bg, fg=TEXT, anchor="w")
            sub.pack(side="left", fill="x", expand=True)
            self.rod_eq_cards.append((card, bar, inner, h, line, cline, cl, tag, sub))
            return card, bar, tag, sub

        def e_num(c):
            self._math_txt(c, "π² ·", size=10, bg=card_bg).pack(side="left", padx=2)
            self._pin_entry(c, "E", width=7, default="210000", bg=card_bg).pack(side="left", padx=2)
            self._math_txt(c, "·", size=10, bg=card_bg).pack(side="left", padx=1)
            self._pin_entry(c, "I", width=9, default="51471.85", bg=card_bg).pack(side="left", padx=2)

        def e_den(c):
            self._pin_entry(c, "v", width=4, default="3.5", bg=card_bg).pack(side="left", padx=2)
            self._math_txt(c, "·", size=10, bg=card_bg).pack(side="left", padx=1)
            self._pin_entry(c, "L_K", width=8, default="1007.975", bg=card_bg).pack(side="left", padx=2)
            self._math_txt(c, "²", size=10, bg=card_bg).pack(side="left")

        def t_num(c):
            self._pin_entry(c, "d", width=5, default=ROD_DEFAULTS["d"], bg=card_bg).pack(side="left", padx=2)
            self._math_txt(c, "² · π · (335 − 0.62 ·", size=10, bg=card_bg).pack(side="left", padx=2)
            self._pin_entry(c, "lam", width=7, default="125.9969", bg=card_bg).pack(side="left", padx=2)
            self._math_txt(c, ")", size=10, bg=card_bg).pack(side="left")

        def t_den(c):
            self._math_txt(c, "4 ·", size=10, bg=card_bg).pack(side="left", padx=2)
            self._pin_entry(c, "v2", width=4, default="3.5", bg=card_bg).pack(side="left", padx=2)

        _, _, tag1, sub1 = eq_card("①", "欧拉公式（细长杆）", "λ > λg", e_num, e_den)
        _, _, tag2, sub2 = eq_card("②", "提特玛亚公式（中粗杆）", "λ ≤ λg", t_num, t_den)

        # 同步两个 v 输入框、λ 手工编辑标记
        def sync_v(src, dst):
            def _cb(_e=None):
                val = self.rod_manual_entries[src].get()
                if self.rod_manual_entries[dst].get() != val:
                    self.rod_manual_entries[dst].delete(0, tk.END)
                    self.rod_manual_entries[dst].insert(0, val)
            return _cb

        self.rod_manual_entries["v"].bind("<KeyRelease>", sync_v("v", "v2"))
        self.rod_manual_entries["v2"].bind("<KeyRelease>", sync_v("v2", "v"))
        self.rod_manual_entries["lam"].bind("<KeyRelease>", lambda e: setattr(self, "_rod_lambda_touched", True))
        for k in ("L_K", "d"):
            self.rod_manual_entries[k].bind("<KeyRelease>", lambda e: setattr(self, "_rod_lambda_touched", False))

        # 符号说明区
        legend = tk.Frame(man_area, bg="#FFFFFF", highlightbackground=BORDER, highlightthickness=1)
        legend.pack(fill="x", padx=14, pady=(0, 6))
        tk.Label(legend, text="符号说明", font=(FONT, 9, "bold"), bg="#FFFFFF", fg=TEXT, anchor="w").pack(fill="x", padx=10, pady=(6, 2))
        lg = tk.Frame(legend, bg="#FFFFFF")
        lg.pack(fill="x", padx=10, pady=(0, 6))
        self._math_txt(lg, "E", size=10, bold=True, bg="#FFFFFF", color="#4B5563").pack(side="left", padx=(0, 4))
        tk.Label(lg, text="弹性模量 = 2.1×10⁵ N/mm²（钢）", font=(FONT, 7), bg="#FFFFFF", fg=MUTED).pack(side="left", padx=(0, 12))
        self._math_txt(lg, "I", size=10, bold=True, bg="#FFFFFF", color="#4B5563").pack(side="left", padx=(0, 4))
        tk.Label(lg, text="转动惯量 = πd⁴/64 ≈ 0.0491d⁴ mm⁴（留空自动）", font=(FONT, 7), bg="#FFFFFF", fg=MUTED).pack(side="left")

        lg2 = tk.Frame(legend, bg="#FFFFFF")
        lg2.pack(fill="x", padx=10, pady=(0, 6))
        self._math_txt(lg2, "Rₑ", size=10, bold=True, bg="#FFFFFF", color="#4B5563").pack(side="left", padx=(0, 4))
        tk.Label(lg2, text="屈服强度", font=(FONT, 7), bg="#FFFFFF", fg=MUTED).pack(side="left", padx=(0, 4))
        self._pin_entry(lg2, "Re", width=6, default=ROD_DEFAULTS["Re"], bg="#FFFFFF").pack(side="left")
        self._math_txt(lg2, "λg = π√(E/(0.8·Rₑ)) =", size=9, bg="#FFFFFF", color=MUTED).pack(side="left", padx=(12, 4))
        self.rod_lg_val = self._math_txt(lg2, "85.428", size=10, bold=True, bg="#FFFFFF", color=ACCENT)
        self.rod_lg_val.pack(side="left")

        # 安装方式 A/B/C 卡片 + 示意图
        mrow2 = tk.Frame(man_area, bg=PANEL, padx=14)
        mrow2.pack(fill="x", pady=(0, 6))
        self.rod_manual_entries["mount"] = tk.StringVar(value="B")
        pills = tk.Frame(mrow2, bg=PANEL)
        pills.pack(side="left", fill="y")
        tk.Label(pills, text="安装类型", font=(FONT, 8), bg=PANEL, fg=MUTED, anchor="w").pack(fill="x")
        pbar = tk.Frame(pills, bg=PANEL)
        pbar.pack(anchor="w", pady=(3, 0))
        self.rod_mount_pills = {}
        for mk, txt in [("A", "A · Lₖ=0.7L"), ("B", "B · Lₖ=L"), ("C", "C · Lₖ=2L")]:
            p = tk.Label(pbar, text=txt, font=(FONT, 8), bg="#FFFFFF", fg=MUTED,
                         highlightbackground=BORDER, highlightthickness=1, padx=6, pady=3, cursor="hand2")
            p.pack(side="left", padx=(0, 4))
            p.bind("<Button-1>", lambda _e, m=mk: self._pick_rod_mount(m))
            self.rod_mount_pills[mk] = p
        self.rod_manual_canvas = tk.Canvas(mrow2, width=154, height=64, bg="#FAFBFD",
                                           highlightbackground=BORDER, highlightthickness=1)
        self.rod_manual_canvas.pack(side="right", padx=(8, 0))
        self._paint_mount_pills("B")
        self._draw_mount_diagram("B", self.rod_manual_canvas)

        man_bar = tk.Frame(man_area, bg=PANEL, padx=14)
        man_bar.pack(fill="x", pady=(2, 6))
        btn(man_bar, "按公式计算", self._compute_rod_manual_ui, primary=True, font_size=9).pack(side="left")
        btn(man_bar, "从油缸页取 d / F", self._sync_rod_manual_from_cylinder, font_size=8).pack(side="left", padx=6)
        btn(man_bar, "恢复默认", self._reset_rod_manual, font_size=8).pack(side="left")

        # 结果卡片
        out_card = tk.Frame(man_area, bg="#F0FAF7", highlightbackground="#BFE3DC", highlightthickness=1)
        out_card.pack(fill="x", padx=14, pady=(0, 8))
        tk.Label(out_card, text="计算结果", font=(FONT, 9, "bold"), bg="#F0FAF7", fg=OK, anchor="w").pack(fill="x", padx=10, pady=(6, 2))
        self.rod_manual_rows = {}
        for key, title, hi in [
            ("lg", "分界细长比 λg", False),
            ("lam", "实际细长比 λ = 4·Lₖ/d", False),
            ("fe", "① 欧拉公式 F", False),
            ("ft", "② 提特玛亚公式 F", False),
            ("lk", "反解允许自由压曲长 Lₖ", True),
            ("L", "允许伸出长度 L（当前安装）", True),
        ]:
            r = tk.Frame(out_card, bg="#F0FAF7")
            r.pack(fill="x", padx=10, pady=1)
            tk.Label(r, text=title, font=(FONT, 8), bg="#F0FAF7", fg=MUTED).pack(side="left")
            val = tk.Label(r, text="—", font=("Times New Roman", 10, "bold"), bg="#F0FAF7",
                           fg=OK if hi else TEXT)
            val.pack(side="right")
            self.rod_manual_rows[key] = val
        self.rod_manual_msg = tk.Label(man_area, text="", font=(FONT, 8), bg=PANEL, fg=MUTED,
                                       anchor="w", justify="left", wraplength=470)
        self.rod_manual_msg.pack(fill="x", padx=14, pady=(0, 10))
        self._set_rod_branch(False, quiet=True)
        man_area.pack_forget()

    def _paint_mount_pills(self, mount):
        for mk, p in getattr(self, "rod_mount_pills", {}).items():
            on = mk == mount
            p.configure(bg=ACCENT_LIGHT if on else "#FFFFFF",
                        fg="#1E40AF" if on else MUTED,
                        highlightbackground=ACCENT if on else BORDER,
                        font=(FONT, 8, "bold" if on else "normal"))

    def _pick_rod_mount(self, mount):
        self.rod_manual_entries["mount"].set(mount)
        self._paint_mount_pills(mount)
        self._draw_mount_diagram(mount, self.rod_manual_canvas)

    def _set_rod_branch(self, euler, quiet=False):
        """高亮当前生效公式（欧拉 / 提特玛亚）。"""
        for idx, (row, badge, pill, cond) in enumerate(getattr(self, "rod_hero_rows", [])):
            on = (idx == 0) == euler if not quiet else False
            self._paint_bg(row, "#E8F0FE" if on else "#F5F8FF")
            badge.configure(bg=ACCENT if on else "#DCE8FF", fg="#FFFFFF" if on else "#1E40AF")
            pill.configure(text=("✔ 当前分支（" + cond.replace("如果 ", "") + "）") if on else cond,
                           bg=ACCENT if on else "#FFFFFF", fg="#FFFFFF" if on else "#4B62A8",
                           highlightbackground=ACCENT if on else "#D5E3FF")
        for idx, (card, bar, inner, h, line, cline, cl, tag, sub) in enumerate(getattr(self, "rod_eq_cards", [])):
            on = (idx == 0) == euler if not quiet else False
            bg = "#F5F9FF" if on else "#FAFBFD"
            self._paint_bg(card, bg)
            bar.configure(bg=ACCENT if on else "#CBD5E1")
            cl.configure(fg=ACCENT if on else MUTED, font=(FONT, 8, "bold" if on else "normal"))
            tag.configure(text="当前分支" if on else "未选分支",
                          bg=ACCENT_LIGHT if on else "#F1F3F6",
                          fg="#1E40AF" if on else MUTED)

    def _draw_mount_diagram(self, mount, canvas=None):
        """在安装方式旁绘制 A/B/C 简笔示意图（154×64）。"""
        cv = canvas if canvas is not None else self.rod_canvas
        cv.delete("all")
        c_line, c_acc, c_cyl = "#334155", ACCENT, "#DBEAFE"
        y = 28
        # 缸筒与活塞杆（长度随安装系数变化，视觉上区分 A/B/C）
        rod_len = {"A": 44, "B": 66, "C": 86}.get(mount, 66)
        x0 = 20
        cv.create_rectangle(x0, y - 11, x0 + 36, y + 11, fill=c_cyl, outline=c_line, width=2)
        cv.create_rectangle(x0 + 32, y - 13, x0 + 37, y + 13, fill="#FFFFFF", outline=c_line, width=1)
        x1 = x0 + 37 + rod_len
        cv.create_line(x0 + 37, y, x1, y, fill=c_acc, width=4)

        if mount == "A":
            # 缸筒端固定，杆端导向
            cv.create_line(10, 8, 10, 46, fill=c_line, width=2)
            for yy in (10, 17, 24, 31, 38, 45):
                cv.create_line(10, yy, 4, yy - 4, fill="#94A3B8", width=1)
            cv.create_polygon(10, y, x0, y - 5, x0, y + 5, fill="#94A3B8")
            cv.create_line(x0 + 37, y, x0 + 37, y - 14, fill=c_line, width=1)
            cv.create_text(x0 + 37, y - 17, text="导向", font=(FONT, 7), fill="#475569")
            label = "A：Lₖ = 0.7L"
        elif mount == "C":
            # 缸筒端固定，杆端自由
            cv.create_line(10, 8, 10, 46, fill=c_line, width=2)
            for yy in (10, 17, 24, 31, 38, 45):
                cv.create_line(10, yy, 4, yy - 4, fill="#94A3B8", width=1)
            cv.create_rectangle(10, y - 11, 13, y + 11, fill="#94A3B8")
            cv.create_line(x1 - 5, y - 4, x1 + 1, y, fill=c_line, width=2)
            cv.create_line(x1 - 5, y + 4, x1 + 1, y, fill=c_line, width=2)
            label = "C：Lₖ = 2L"
        else:
            # B：两端铰接
            cv.create_oval(6, y - 5, 16, y + 5, fill="#FFFFFF", outline=c_line, width=2)
            cv.create_line(2, y, 6, y, fill=c_line, width=1)
            cv.create_oval(x1 - 5, y - 5, x1 + 5, y + 5, fill="#FFFFFF", outline=c_line, width=2)
            cv.create_line(x1 + 5, y, x1 + 11, y, fill=c_line, width=1)
            label = "B：Lₖ = L"
        cv.create_text(76, 55, text=label, font=(FONT, 8, "bold"), fill=ACCENT)

    def _apply_selected_spec(self):
        idx = self.spec_combo.current()
        if idx < 0 or idx >= len(getattr(self, "_spec_list", [])):
            self.spec_info.configure(text="请先从列表中选择一条规格", fg=ERROR)
            return
        spec = self._spec_list[idx]
        ents = self.module_entries["cylinder"]
        ents["D"].delete(0, tk.END)
        ents["D"].insert(0, str(spec["D"]))
        ents["d"].delete(0, tk.END)
        ents["d"].insert(0, str(spec["d"]))
        if spec["series"] == "UY 冶金":
            try:
                p = float(self.spec_p_var.get())
            except ValueError:
                self.spec_info.configure(text="对照压力 p 格式无效，请输入数字（如 12.5）", fg=ERROR)
                return
        else:
            p = float(spec["p"])
            self.spec_p_var.set(fmt_number(p, 2))
        ents["p"].delete(0, tk.END)
        ents["p"].insert(0, fmt_number(p, 2))
        fp, fl = manual_forces(spec, p)
        if fp is None:
            a1 = math.pi * spec["D"] ** 2 / 4
            a2 = math.pi * (spec["D"] ** 2 - spec["d"] ** 2) / 4
            info = (f"{spec['id']} 已回填 D={spec['D']}、d={spec['d']} mm、p={fmt_number(p,2)} MPa；"
                    f"非手册 5 档压力，按 A·p 推算理论推力 {fmt_number(p*a1/1000,2)} kN / "
                    f"拉力 {fmt_number(p*a2/1000,2)} kN（η=1，非手册原值）。{spec['extra']}")
        else:
            info = (f"{spec['id']} 已回填 D={spec['D']}、d={spec['d']} mm、p={fmt_number(p,2)} MPa；"
                    f"手册理论推力 {fmt_number(fp,2)} kN / 拉力 {fmt_number(fl,2)} kN（η=1）；"
                    + (f"最大行程 {spec['max_stroke']} mm。" if spec["max_stroke"] else "") + spec["extra"])
        self.spec_info.configure(text=info, fg=OK)
        self.status_var.set(f"已回填规格 {spec['id']}（η 仍为 {ents['eta'].get()}，可手改）")
        self._sync_rod_force()

    def _sync_rod_force(self):
        """取油缸页当前参数算出的伸出推力作为杆长校核推力。"""
        ents = self.module_entries["cylinder"]
        vals = {k: e.get().strip() for k, e in ents.items()}
        vals["spec_id"] = self.spec_id_var.get()
        rows, err = compute_module("cylinder", vals, self.precision.get())
        if err:
            self.rod_msg.configure(text="取当前推力失败：" + err, fg=ERROR)
            return
        f_push_kn = None
        for r in rows:
            if r["name"] == "伸出推力 F推" and r["unit"] == "kN":
                f_push_kn = r["value"]
                break
        if f_push_kn is not None:
            self.rod_entries["F"].delete(0, tk.END)
            self.rod_entries["F"].insert(0, f_push_kn)
            self.rod_msg.configure(text=f"已取当前伸出推力 {f_push_kn} kN（含 η={ents['eta'].get()}）；可手改其它工况。",
                                   fg=MUTED)
            self.rod_entries["d"].delete(0, tk.END)
            self.rod_entries["d"].insert(0, ents["d"].get().strip())

    def _compute_rod(self):
        vals = {k: w.get().strip() for k, w in self.rod_entries.items()}
        idx = self.spec_combo.current() if self.spec_combo else -1
        spec = self._spec_list[idx] if (idx is not None and idx >= 0 and idx < len(getattr(self, "_spec_list", []))) else None
        if spec and spec.get("max_stroke"):
            vals["max_stroke"] = str(spec["max_stroke"])
        res = compute_rod_length(vals, self.precision.get())
        if not res["ok"]:
            self.rod_result_main.configure(text="允许伸出长度 L = — mm", fg=ERROR)
            self.rod_msg.configure(text=res["error"], fg=ERROR)
            self.status_var.set("杆长校核失败：" + res["error"])
            return
        p = self.precision.get()
        L = fmt_number(res["L"], p)
        LK = fmt_number(res["L_K"], p)
        branch = res["branch"]
        mount = vals["mount"].upper()
        self.rod_result_main.configure(text=f"允许伸出长度 L（{mount} 型）= {L} mm", fg=OK)
        txt = (f"自由压曲长度 Lₖ = {LK} mm；{branch}，λ = {fmt_number(res['lambda'],p)}，"
               f"λg = {fmt_number(res['lambda_g'],p)}")
        if spec and spec.get("max_stroke"):
            txt += f"；手册最大行程 {spec['max_stroke']} mm，建议取 min = {fmt_number(min(res['L'], spec['max_stroke']), p)} mm"
        if res.get("warning"):
            txt += "\n" + res["warning"]
        self.rod_msg.configure(text=txt, fg=WARN if res.get("warning") else MUTED)
        self._set_rod_branch("欧拉" in branch)
        self.last_result = f"允许伸出长度 L = {L} mm（{mount}型，{branch}）"
        self.hist.add("杆长校核",
                      f"d={vals['d']}mm, F={vals['F']}kN, R_e={vals['Re']}MPa, {mount}型",
                      self.last_result, "活塞杆强度")
        self.status_var.set("杆长校核：" + txt.replace("\n", " "))
        if self.history_win and self.history_win.winfo_exists():
            self._refresh_history()

    def _switch_rod_mode(self):
        manual = self.rod_mode_var.get() == "manual"
        if manual:
            self.rod_auto_area.pack_forget()
            self.rod_manual_area.pack(fill="both", expand=True)
            self._update_manual_fields()
        else:
            self.rod_manual_area.pack_forget()
            self.rod_auto_area.pack(fill="both", expand=True)

    def _update_manual_fields(self):
        if not hasattr(self, "rod_manual_entries") or "F" not in self.rod_manual_entries:
            return
        to_length = self.rod_manual_entries["mode"].get().startswith("已知 F")
        self.rod_manual_entries["F"].configure(state="normal" if to_length else "disabled")
        self.rod_manual_rows["fe"].configure(text="—")
        self.rod_manual_rows["ft"].configure(text="—")

    def _sync_rod_manual_from_cylinder(self):
        ents = self.module_entries.get("cylinder", {})
        m = self.rod_manual_entries
        if "d" in ents:
            m["d"].delete(0, tk.END)
            m["d"].insert(0, ents["d"].get().strip())
        vals = {k: e.get().strip() for k, e in ents.items()}
        vals["spec_id"] = self.spec_id_var.get()
        rows, err = compute_module("cylinder", vals, self.precision.get())
        if not err:
            for r in rows:
                if r["name"] == "伸出推力 F推" and r["unit"] == "kN":
                    m["F"].configure(state="normal")
                    m["F"].delete(0, tk.END)
                    m["F"].insert(0, r["value"])
                    break
        self._rod_lambda_touched = False
        self.rod_manual_msg.configure(text="已带入油缸页 d 与含效率推力 F推；E / I / v / Rₑ / Lₖ 均可直接改。", fg=MUTED)

    def _reset_rod_manual(self):
        m = self.rod_manual_entries
        defaults = {"E": "210000", "I": "51471.85", "v": "3.5", "v2": "3.5",
                    "d": ROD_DEFAULTS["d"], "Re": ROD_DEFAULTS["Re"],
                    "F": ROD_DEFAULTS["F"], "L_K": "1007.975", "lam": "125.9969"}
        for k, v in defaults.items():
            e = m[k]
            e.configure(state="normal")
            e.delete(0, tk.END)
            e.insert(0, v)
        self._pick_rod_mount("B")
        self._rod_lambda_touched = False
        self._update_manual_fields()
        self._compute_rod_manual_ui()

    def _compute_rod_manual_ui(self):
        m = {k: (w.get().strip() if hasattr(w, "get") else "") for k, w in self.rod_manual_entries.items()}
        to_length = m["mode"].startswith("已知 F")
        m["mode"] = "F_to_L" if to_length else "L_to_F"
        p = self.precision.get()
        if to_length and self._rod_lambda_touched:
            # 直接改了公式中的 λ，则按 λ = 4·Lₖ/d 反推 Lₖ
            try:
                lam_in = float(m["lam"])
                d_in = float(m["d"])
                if lam_in <= 0 or d_in <= 0:
                    raise ValueError
                m["L_K"] = fmt_number(lam_in * d_in / 4.0, 6)
            except ValueError:
                self.rod_manual_msg.configure(text="λ 或 d 格式无效，无法由 λ = 4·Lₖ/d 反推 Lₖ", fg=ERROR)
                return
        res = compute_rod_manual(m, p)
        if not res["ok"]:
            for v in self.rod_manual_rows.values():
                v.configure(text="—")
            self.rod_eq_cards[0][-1].configure(text="—")
            self.rod_eq_cards[1][-1].configure(text="—")
            self.rod_manual_msg.configure(text=res["error"], fg=ERROR)
            self.status_var.set("手工计算失败：" + res["error"])
            return
        E = m.get("E") or "210000"
        I = fmt_number(res["I"], 2)
        v = m.get("v") or "3.5"
        d = m.get("d") or "32"
        lam = res["lambda"]
        lk = res.get("L_K") if res.get("L_K") is not None else float(m.get("L_K") or 0)
        mount = self.rod_manual_entries["mount"].get()
        k = res.get("k", ROD_MOUNT_K.get(mount, 1))
        self.rod_eq_cards[0][-1].configure(
            text=f"F = π²×{E}×{I}/({v}×{fmt_number(lk,3)}²) = {fmt_number(res['f_e'],p)} kN")
        ft_txt = (f"F = {d}²×π×(335−0.62×{fmt_number(lam,p)})/(4×{v}) = {fmt_number(res['f_t'],p)} kN"
                  if res["f_t"] > 0 else
                  f"F = {d}²×π×(335−0.62×{fmt_number(lam,p)})/(4×{v}) = 负值/不适用")
        self.rod_eq_cards[1][-1].configure(text=ft_txt)
        self.rod_lg_val.configure(text=fmt_number(res["lambda_g"], 3))
        if to_length:
            self.rod_manual_entries["L_K"].delete(0, tk.END)
            self.rod_manual_entries["L_K"].insert(0, fmt_number(lk, 3))
        if not self._rod_lambda_touched or not to_length:
            self.rod_manual_entries["lam"].delete(0, tk.END)
            self.rod_manual_entries["lam"].insert(0, fmt_number(lam, 4))
        self._rod_lambda_touched = False
        self._set_rod_branch("欧拉" in res["branch"])
        self.rod_manual_rows["lg"].configure(text=fmt_number(res["lambda_g"], p))
        self.rod_manual_rows["lam"].configure(text=fmt_number(lam, p))
        self.rod_manual_rows["fe"].configure(text=fmt_number(res["f_e"], p) + " kN")
        self.rod_manual_rows["ft"].configure(text=(fmt_number(res["f_t"], p) + " kN")
                                             if res["f_t"] > 0 else "不适用（λ > λg 或为负）")
        self.rod_manual_rows["lk"].configure(text=fmt_number(lk, p) + " mm")
        if to_length:
            self.rod_manual_rows["L"].configure(text=f"{fmt_number(lk / k, p)} mm（{mount} 型，Lₖ/{fmt_number(k,2)}）")
        else:
            self.rod_manual_rows["L"].configure(text=f"{fmt_number(lk / k, p)} mm（{mount} 型）")
        txt = "选用：" + res["branch"]
        if res.get("warning"):
            txt += "\n" + res["warning"]
        self.rod_manual_msg.configure(text=txt, fg=WARN if res.get("warning") else MUTED)
        if to_length:
            summary = f"手工计算（{res['branch']}）：Lₖ={fmt_number(lk,p)} mm，L={fmt_number(lk/k,p)} mm（{mount}型）"
        else:
            summary = f"手工计算（{res['branch']}）：允许推力 F={fmt_number(res['F_allow'],p)} kN"
        self.last_result = summary
        self.hist.add("杆长度手工计算",
                      f"E={m.get('E')}, v={m.get('v')}, d={m.get('d')}, R_e={m.get('Re')}, "
                      f"I={m.get('I') or 'πd⁴/64'}, {m['mode']}",
                      summary, "活塞杆强度")
        self.status_var.set("手工计算：" + txt.replace("\n", " "))
        if self.history_win and self.history_win.winfo_exists():
            self._refresh_history()

    # ------------------------- 通用模块计算 --------------------------
    def _reset_module(self, module):
        mid = module["id"]
        if mid == "weight":
            entries = self.module_entries["weight"]
            defaults = {k: d for k, l, u, d, t in module["fields"]}
            for key, val in defaults.items():
                if key in entries and isinstance(entries[key], tk.Entry):
                    entries[key].delete(0, tk.END)
                    entries[key].insert(0, val)
                    entries[key].configure(bg="#FAFBFD")
            self.weight_kind_cb.set("板材")
            self.weight_mat_cb.set("碳钢")
            self.weight_apply_kind()
            self.module_errors[mid].configure(text="已恢复默认参数", fg=MUTED)
            return
        for key, label, unit, default, tip in module["fields"]:
            e = self.module_entries[mid][key]
            e.delete(0, tk.END)
            e.insert(0, default)
            e.configure(bg="#FAFBFD")
        self.spec_id_var.set("")
        self.spec_info.configure(text="选择规格后点「回填」，自动填入 D / d / p 并显示手册理论值。", fg=MUTED)
        self.module_errors[mid].configure(text="已恢复默认参数", fg=MUTED)

    def _compute_module(self, module):
        mid = module["id"]
        vals = {k: w.get().strip() for k, w in self.module_entries[mid].items()}
        if mid == "cylinder":
            vals["spec_id"] = self.spec_id_var.get()
        rows, err = compute_module(mid, vals, self.precision.get())
        err_lbl = self.module_errors[mid]
        for key, label, unit, default, tip in module["fields"]:
            self.module_entries[mid][key].configure(bg="#FAFBFD")
        tree = self.module_trees[mid]
        if err:
            err_lbl.configure(text=err, fg=ERROR)
            for key, label, unit, default, tip in module["fields"]:
                if label in err:
                    self.module_entries[mid][key].configure(bg=ERROR_BG)
            self.status_var.set(f"参数错误：{err}")
            return
        err_lbl.configure(text=f"计算完成，共 {len(rows)} 项结果（精度 {self.precision.get()} 位）", fg=OK)
        self._fill_tree(tree, rows)
        param_str = "，".join(f"{k}={vals[k]}" for k in vals if vals[k] and k not in ("rho", "eta"))
        summary = "；".join(f"{r['name']}={r['value']}{r['unit']}" for r in rows[:4])
        self.last_result = "；".join(f"{r['name']} {r['value']}{r['unit']}" for r in rows)
        self.hist.add("模块", param_str, f"共 {len(rows)} 项：{summary}", module["name"])
        self.status_var.set(f"{module['name']} 计算完成：{summary}")
        if mid == "cylinder":
            self._sync_rod_force()
        if self.history_win and self.history_win.winfo_exists():
            self._refresh_history()

    def _copy_module(self, mid):
        tree = self.module_trees[mid]
        lines = []
        for item in tree.get_children():
            v = tree.item(item, "values")
            lines.append(f"{v[0]}：{v[1]} {v[2]}  [{v[3]}]")
        if lines:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(lines))
            self.status_var.set("已复制全部结果到剪贴板")

    # ------------------------ 置顶迷你条 ---------------------------
    def _mini_clamp(self, x, y):
        sw, sh = self.mini.winfo_screenwidth(), self.mini.winfo_screenheight()
        return max(0, min(x, sw - 520)), max(0, min(y, sh - 58))

    def _build_mini(self):
        self.mini = tk.Toplevel(self.root)
        self.mini.overrideredirect(True)
        self.mini.attributes("-topmost", True)
        self.mini.attributes("-alpha", self.cfg.data["mini_alpha"])
        self.mini.configure(bg=PANEL)
        x, y = self._mini_clamp(*self.cfg.data["mini_pos"])
        self.mini.geometry(f"520x58+{x}+{y}")
        self.mini.withdraw()

        wrap = tk.Frame(self.mini, bg=PANEL, highlightbackground=ACCENT, highlightthickness=1)
        wrap.pack(fill="both", expand=True, padx=1, pady=1)

        drag = tk.Frame(wrap, bg="#E8F0FE", width=24)
        drag.pack(side="left", fill="y")
        tk.Label(drag, text="⋮⋮", font=(FONT, 10), bg="#E8F0FE", fg=ACCENT,
                 cursor="fleur").pack(expand=True, fill="both")

        vcmd = (self.root.register(lambda s: self._formula_insert(s)), "%S")
        e = tk.Entry(wrap, font=(FONT, 12), bg="#FAFBFD", fg=TEXT, relief="flat",
                     highlightbackground=BORDER, highlightthickness=1,
                     validate="key", validatecommand=vcmd)
        e.pack(side="left", fill="x", expand=True, padx=4, pady=10, ipady=4)
        self.mini_entry = e
        self._attach_undo(e)
        e.bind("<Return>", lambda ev: self._compute_mini())
        e.bind("<Escape>", lambda ev: self._switch_to_main())

        self.mini_result = tk.Label(wrap, text="结果", font=(FONT, 11, "bold"), bg=PANEL, fg=ACCENT, width=16, anchor="e")
        self.mini_result.pack(side="left", padx=4)
        btn(wrap, "=", self._compute_mini, width=2, primary=True).pack(side="left", padx=2)
        btn(wrap, "展开", self._switch_to_main).pack(side="left", padx=2)
        btn(wrap, "×", self._switch_to_main, width=2).pack(side="left", padx=(2, 6))

        # 除输入框和按钮外，整条均可拖动
        self._bind_mini_drag(wrap)

    def _bind_mini_drag(self, widget):
        widget.bind("<ButtonPress-1>", self._mini_press)
        widget.bind("<B1-Motion>", self._mini_move)
        widget.bind("<ButtonRelease-1>", self._mini_release)
        for ch in widget.winfo_children():
            if isinstance(ch, (tk.Entry, tk.Button)):
                continue
            self._bind_mini_drag(ch)

    def _mini_press(self, event):
        self._mini_drag = (event.x_root - self.mini.winfo_x(), event.y_root - self.mini.winfo_y())

    def _mini_move(self, event):
        if self._mini_drag:
            x, y = self._mini_clamp(event.x_root - self._mini_drag[0], event.y_root - self._mini_drag[1])
            self.mini.geometry(f"+{x}+{y}")

    def _mini_release(self, event=None):
        if self._mini_drag:
            self._mini_drag = None
            x, y = self._mini_clamp(self.mini.winfo_x(), self.mini.winfo_y())
            self.cfg.data["mini_pos"] = [x, y]
            self.cfg.save()

    def _set_mini_alpha(self, value):
        a = min(1.0, max(0.5, float(value)))
        self.mini.attributes("-alpha", a)
        self.cfg.data["mini_alpha"] = a
        self.cfg.save()

    def _compute_mini(self):
        raw = self.mini_entry.get().strip()
        if not raw:
            self.mini_result.configure(text="请输入算式", fg=ERROR)
            return
        res = evaluate_input(raw, self.precision.get())
        if not res["ok"]:
            self.mini_result.configure(text=(res.get("error") or "错误")[:18], fg=ERROR)
            return
        self.mini_result.configure(text=res["result"][:18], fg=ACCENT)
        self.last_result = res["result"]
        self.hist.add("迷你条", raw, res["result"])
        self.status_var.set(f"迷你条计算：{raw} = {res['result']}")
        if self.history_win and self.history_win.winfo_exists():
            self._refresh_history()

    def _switch_to_mini(self):
        self.root.withdraw()
        self.main_visible = False
        x, y = self._mini_clamp(*self.cfg.data["mini_pos"])
        self.mini.geometry(f"520x58+{x}+{y}")
        self.mini.deiconify()
        self.mini_visible = True
        self.mini_entry.focus_set()

    def _switch_to_main(self):
        self._mini_release()
        self.mini.withdraw()
        self.mini_visible = False
        self.root.deiconify()
        self.root.lift()
        self.main_visible = True

    # ------------------------ 历史面板 -----------------------------
    def _toggle_history(self):
        if self.history_win and self.history_win.winfo_exists():
            self.history_win.destroy()
            self.history_win = None
            return
        w = tk.Toplevel(self.root)
        w.title("历史记录")
        w.geometry("760x460+180+120")
        w.configure(bg=BG)
        self.history_win = w
        top = tk.Frame(w, bg=PANEL, height=42)
        top.pack(fill="x")
        tk.Label(top, text=f"历史记录（{len(self.hist.records)} 条，最多 500 条）",
                 font=(FONT, 10, "bold"), bg=PANEL, fg=TEXT).pack(side="left", padx=12)
        btn(top, "导出 CSV", self._export_history).pack(side="right", padx=4, pady=6)
        self.clear_btn = btn(top, "清空记录", self._clear_history)
        self.clear_btn.pack(side="right", padx=4, pady=6)
        self.clear_confirm = False

        cols = ("time", "kind", "input", "result")
        tree = ttk.Treeview(w, columns=cols, show="headings")
        for c, title, width in zip(cols, ["时间", "类型", "输入 / 模块与参数", "结果"], [145, 80, 345, 175]):
            tree.heading(c, text=title)
            tree.column(c, width=width, anchor="w")
        tree.pack(fill="both", expand=True, padx=10, pady=10)
        tree.bind("<Double-1>", lambda e: self._history_insert(tree))
        sb = ttk.Scrollbar(w, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        self.history_tree = tree
        self._refresh_history()
        w.protocol("WM_DELETE_WINDOW", lambda: (w.destroy(), setattr(self, "history_win", None)))

    def _refresh_history(self):
        if not hasattr(self, "history_tree") or not self.history_tree.winfo_exists():
            return
        t = self.history_tree
        t.delete(*t.get_children())
        for r in reversed(self.hist.records[-500:]):
            inp = r["input"] + (f"  [{r['module']}]" if r.get("module") else "")
            t.insert("", tk.END, values=(r["time"], r["kind"], inp, r["result"]))
        for child in self.history_win.winfo_children():
            if isinstance(child, tk.Frame):
                for lab in child.winfo_children():
                    if isinstance(lab, tk.Label) and "历史记录（" in str(lab.cget("text")):
                        lab.configure(text=f"历史记录（{len(self.hist.records)} 条，最多 500 条）")

    def _history_insert(self, tree):
        sel = tree.selection()
        if not sel:
            return
        vals = tree.item(sel[0], "values")
        if vals[1] in ("公式", "方程", "迷你条"):
            self.formula_entry.delete(0, tk.END)
            self.formula_entry.insert(0, vals[2])
            self.root.deiconify()
            self._select_tab("formula")
            self.formula_entry.focus_set()

    def _clear_history(self):
        if not self.clear_confirm:
            self.clear_confirm = True
            self.clear_btn.configure(text="确认清空？", fg=ERROR)
            return
        self.hist.clear()
        self.clear_confirm = False
        self.clear_btn.configure(text="清空记录", fg=TEXT)
        self._refresh_history()
        self.status_var.set("历史记录已清空")

    def _export_history(self):
        path = filedialog.asksaveasfilename(
            parent=self.history_win, title="导出历史记录",
            defaultextension=".csv", initialfile="李工自用计算器V1.0-历史.csv",
            filetypes=[("CSV 文件", "*.csv")],
        )
        if path:
            self.hist.export_csv(path)
            self.status_var.set(f"已导出历史到 {path}")

    # ------------------------ 设置窗口 -----------------------------
    def _open_settings(self):
        if self.settings_win and self.settings_win.winfo_exists():
            self.settings_win.lift()
            return
        w = tk.Toplevel(self.root)
        w.title("设置")
        w.geometry("620x560+220+100")
        w.minsize(600, 520)
        w.configure(bg=BG)
        self.settings_win = w

        pcard = tk.Frame(w, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        pcard.pack(fill="x", padx=14, pady=12)
        tk.Label(pcard, text="显示精度", font=(FONT, 10, "bold"), bg=PANEL, fg=TEXT).pack(anchor="w", padx=12, pady=(10, 6))
        row = tk.Frame(pcard, bg=PANEL)
        row.pack(anchor="w", padx=12, pady=(0, 10))
        for p in (2, 3, 4, 6):
            tk.Radiobutton(row, text=f"{p} 位小数", variable=self.precision, value=p,
                           bg=PANEL, font=(FONT, 9), command=lambda x=p: self._set_precision(x)).pack(side="left", padx=8)

        acard = tk.Frame(w, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        acard.pack(fill="x", padx=14, pady=(0, 12))
        tk.Label(acard, text="置顶迷你条", font=(FONT, 10, "bold"), bg=PANEL, fg=TEXT).pack(anchor="w", padx=12, pady=(10, 4))
        arow = tk.Frame(acard, bg=PANEL)
        arow.pack(fill="x", padx=12, pady=(0, 10))
        tk.Label(arow, text="透明度", font=(FONT, 9), bg=PANEL, fg=TEXT).pack(side="left")
        aval = tk.DoubleVar(value=self.cfg.data["mini_alpha"])
        sc = tk.Scale(arow, from_=0.50, to=1.00, resolution=0.05, orient="horizontal",
                      variable=aval, length=240, bg=PANEL, font=(FONT, 8),
                      command=lambda v: self._set_mini_alpha(float(v)))
        sc.pack(side="left", padx=8)
        self.alpha_var = aval
        tk.Label(arow, text="0.50 透明 ~ 1.00 不透明；位置自动记忆，整条空白处可拖动",
                 font=(FONT, 8), bg=PANEL, fg=MUTED).pack(side="left", padx=6)

        hcard = tk.Frame(w, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        hcard.pack(fill="both", expand=True, padx=14)
        tk.Label(hcard, text="全局显隐快捷键", font=(FONT, 10, "bold"), bg=PANEL, fg=TEXT).pack(anchor="w", padx=12, pady=(10, 2))
        tk.Label(hcard, text="在其他软件中也能唤出/隐藏；必须含修饰键（Ctrl / Alt / Shift / Win），内置键不可占用。格式如 Ctrl+Alt+K",
                 font=(FONT, 8), bg=PANEL, fg=MUTED, anchor="w").pack(fill="x", padx=12)

        entries = {}
        status_labels = {}
        for action, label in HOTKEY_LABELS.items():
            r = tk.Frame(hcard, bg=PANEL)
            r.pack(fill="x", padx=12, pady=6)
            tk.Label(r, text=label, font=(FONT, 9), bg=PANEL, fg=TEXT, width=24, anchor="w").pack(side="left")
            e = tk.Entry(r, font=(FONT, 10), width=22, bg="#FAFBFD", relief="flat",
                         highlightbackground=BORDER, highlightthickness=1)
            e.insert(0, self.hotkeys[action])
            self._attach_undo(e)
            e.pack(side="left", padx=6, ipady=3)
            st = tk.Label(r, text="", font=(FONT, 8), bg=PANEL, anchor="w")
            st.pack(side="left", fill="x", expand=True)
            entries[action] = e
            status_labels[action] = st

        save_btn = None

        def validate_all():
            ok_all = True
            current = {k: v.get().strip() for k, v in entries.items()}
            for action, e in entries.items():
                conflict = check_hotkey_conflict(e.get().strip(), current, self_key=action)
                if conflict:
                    status_labels[action].configure(text=conflict, fg=ERROR)
                    e.configure(highlightbackground=ERROR, bg=ERROR_BG)
                    ok_all = False
                else:
                    _, _, canon = parse_hotkey(e.get().strip())
                    status_labels[action].configure(text=f"可用：{canon}", fg=OK)
                    e.configure(highlightbackground=BORDER, bg="#FAFBFD")
            if save_btn is not None:
                save_btn.configure(state="normal" if ok_all else "disabled")
            return ok_all

        for e in entries.values():
            e.bind("<KeyRelease>", lambda ev: validate_all())

        bar = tk.Frame(w, bg=BG)
        bar.pack(fill="x", padx=14, pady=12)
        btn(bar, "恢复默认热键", lambda: self._reset_hotkey_entries(entries, validate_all)).pack(side="left")
        btn(bar, "取消", w.destroy).pack(side="right", padx=6)
        save_btn = btn(bar, "保存设置", lambda: self._save_settings(entries, aval, validate_all, w), primary=True)
        save_btn.pack(side="right")
        validate_all()
        w.protocol("WM_DELETE_WINDOW", w.destroy)

    def _reset_hotkey_entries(self, entries, validate_all):
        for action, e in entries.items():
            e.delete(0, tk.END)
            e.insert(0, DEFAULT_HOTKEYS[action])
        validate_all()

    def _save_settings(self, entries, alpha_var, validate_all, win):
        if not validate_all():
            return
        self.hotkeys = {k: v.get().strip() for k, v in entries.items()}
        self.cfg.data["hotkeys"] = dict(self.hotkeys)
        self.cfg.data["mini_alpha"] = float(alpha_var.get())
        self.cfg.save()
        self._set_mini_alpha(float(alpha_var.get()))
        self.hotkey_mgr.rebind(self.hotkeys)
        self.status_var.set("设置已保存，全局快捷键与迷你条透明度已应用")
        self.root.after(300, self._check_hotkey_status)
        win.destroy()

    # --------------------- 快捷键与全局回调 ------------------------
    def _copy_last_result(self):
        if not self.last_result:
            self.status_var.set("暂无可复制的结果")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self.last_result)
        self.status_var.set("已复制结果到剪贴板")

    def _attach_undo(self, entry, var=None):
        if var is None:
            var = tk.StringVar(value=entry.get())
            entry.configure(textvariable=var)
        key = str(entry)
        self._undo_stacks[key] = []
        self._undo_prev[key] = var.get()

        def on_write(*args):
            if self._undo_lock:
                return
            self._undo_stacks[key].append(self._undo_prev[key])
            if len(self._undo_stacks[key]) > 60:
                self._undo_stacks[key].pop(0)
            self._undo_prev[key] = var.get()

        var.trace_add("write", on_write)

    def _undo_focused(self, event=None):
        key = str(event.widget) if event else str(self.root.focus_get())
        stack = self._undo_stacks.get(key)
        if not stack:
            return None
        self._undo_lock = True
        val = stack.pop()
        self._undo_prev[key] = val
        event.widget.setvar(str(event.widget.cget("textvariable")), val)
        self._undo_lock = False
        return "break"

    def _bind_shortcuts(self):
        self.root.bind_all("<Control-h>", lambda e: self._toggle_history())
        self.root.bind_all("<Control-H>", lambda e: self._toggle_history())
        self.root.bind_all("<Control-c>", self._smart_copy)
        self.root.bind_all("<Control-C>", self._smart_copy)
        self.root.bind_all("<Control-z>", self._undo_focused)
        self.root.bind_all("<Control-Z>", self._undo_focused)

    def _smart_copy(self, event):
        w = event.widget
        try:
            if w.selection_get():
                return None
        except Exception:
            pass
        self._copy_last_result()
        return "break"

    def _global_hotkey_callback(self, action):
        self.root.after(0, lambda: self._handle_global_action(action))

    def _handle_global_action(self, action):
        if action == "show_main":
            if self.main_visible:
                self._switch_to_mini()
            else:
                self._switch_to_main()
        elif action == "show_mini":
            if self.mini_visible:
                self._switch_to_main()
            else:
                self._switch_to_mini()
        elif action == "show_history":
            self._toggle_history()

    def _on_close(self):
        self.hotkey_mgr.stop()
        self.root.destroy()


if __name__ == "__main__":
    MechCalcApp()
