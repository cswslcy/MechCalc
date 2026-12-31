# -*- coding: utf-8 -*-
"""李工自用计算器V1.0 - 计算内核、工程公式、规格数据、配置与历史存储。"""

import csv
import json
import math
import os
import re
import sys
from datetime import datetime

import sympy as sp
from sympy.parsing.sympy_parser import (
    parse_expr,
    standard_transformations,
    implicit_multiplication_application,
    convert_xor,
)

from specs import CYLINDER_SPECS, SECTION_TABLES, MATERIAL_DENSITIES

TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)

LOCAL_DICT = {
    "pi": sp.pi,
    "e": sp.E,
    "E": sp.E,
    "sqrt": sp.sqrt,
    "sin": sp.sin,
    "cos": sp.cos,
    "tan": sp.tan,
    "asin": sp.asin,
    "acos": sp.acos,
    "atan": sp.atan,
    "log": sp.log,
    "ln": sp.log,
    "log10": lambda x: sp.log(x, 10),
    "exp": sp.exp,
    "abs": sp.Abs,
    "factorial": sp.factorial,
    "deg": sp.pi / 180,
}

ALLOWED_CHARS = re.compile(r"^[0-9A-Za-zπΠ×÷−–—（）＝．，√²³°+\-*/^=().,\s]$")
SQRT_ATOM = re.compile(r"√([0-9]+(?:\.[0-9]+)?|[A-Za-z_]+|\([^)]*\))")

# 默认选用空闲概率较高的组合；启动时若被系统/其他软件占用会在状态栏提示
DEFAULT_HOTKEYS = {
    "show_main": "Ctrl+Alt+K",
    "show_mini": "Ctrl+Alt+J",
    "show_history": "Ctrl+Alt+N",
}

RESERVED_SHORTCUTS = {
    "enter": "Enter 计算",
    "escape": "Esc 清空/退出迷你条",
    "ctrl+c": "Ctrl+C 复制结果",
    "ctrl+z": "Ctrl+Z 撤销",
    "ctrl+h": "Ctrl+H 历史面板",
}

HOTKEY_LABELS = {
    "show_main": "显示/隐藏 主窗口",
    "show_mini": "显示/隐藏 置顶迷你条",
    "show_history": "显示/隐藏 历史面板",
}

# 活塞杆弯曲计算（力士乐资料：铰接导向，安全系数 v=3.5，钢 E=2.1×10⁵ N/mm²）
ROD_E = 2.1e5
ROD_V = 3.5
ROD_RE_DEFAULT = 355.0
ROD_MOUNT_K = {"A": 0.7, "B": 1.0, "C": 2.0}
ROD_MOUNT_LABEL = {
    "A": "A 型：L_K = 0.7 L（缸筒端固定、杆端铰接导向）",
    "B": "B 型：L_K = L（两端铰接导向）",
    "C": "C 型：L_K = 2 L（一端固定、另一端自由/悬臂）",
}


def data_dir():
    """单文件 exe 与源码均使用程序同目录存放配置和历史。"""
    base = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
    try:
        os.makedirs(base, exist_ok=True)
        probe = os.path.join(base, ".write_probe")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return base
    except OSError:
        fallback = os.path.join(os.path.expanduser("~"), "MechCalcData")
        os.makedirs(fallback, exist_ok=True)
        return fallback


def fmt_number(value, precision=4):
    """按设定精度格式化数值：去尾零，过大/过小自动科学计数法。"""
    if value is None:
        return "—"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(v):
        return "—"
    if abs(v) < 10 ** (-precision - 2):
        v = 0.0
    if abs(v) >= 1e8 or (v != 0 and abs(v) < 1e-4):
        return f"{v:.{precision}e}"
    s = f"{v:.{precision}f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def pretty_expr(expr):
    """把 sympy 表达式回显为接近手写数学的格式。"""
    s = sp.sstr(expr).replace("pi", "π").replace("sqrt(", "√(")
    s = s.replace("**2", "²").replace("**3", "³")
    return s


def validate_chars(text):
    """实时字符拦截：返回 (是否合法, 错误原因)。"""
    for ch in text:
        if not ALLOWED_CHARS.match(ch):
            return False, f"不支持的字符「{ch}」，仅允许数字、字母、运算符、括号及 π、√ 等"
    if text.count("=") > 1:
        return False, "等式只能包含一个「=」"
    return True, ""


def normalize_expr(text):
    repl = {
        "π": "pi", "Π": "pi", "×": "*", "÷": "/", "−": "-", "–": "-", "—": "-",
        "（": "(", "）": ")", "＝": "=", "．": ".", "，": ",", "²": "**2", "³": "**3",
        "°": "*pi/180",
    }
    out = "".join(repl.get(ch, ch) for ch in text)
    out = SQRT_ATOM.sub(r"sqrt(\1)", out)
    out = out.replace("√", "sqrt")
    return out.strip()


def parse_expression(expr_str):
    try:
        return parse_expr(expr_str, local_dict=LOCAL_DICT, transformations=TRANSFORMS, evaluate=True)
    except Exception as exc:
        msg = str(exc)
        lower = msg.lower()
        if any(k in lower for k in ("expected", "syntax", "unexpected", "starred", "list index", "token", "parenthes")):
            raise ValueError("算式语法有误：请检查括号配对、运算符位置与函数名（如 sqrt(2)、sin(30°)）") from exc
        raise ValueError(f"无法解析算式：{msg[:80]}") from exc


def evaluate_input(raw, precision=4):
    """统一入口：表达式求值 或 一元方程求解。返回结构化结果。"""
    ok, reason = validate_chars(raw)
    if not ok:
        return {"ok": False, "error": reason}
    text = raw.strip()
    if not text:
        return {"ok": False, "error": ""}
    norm = normalize_expr(text)
    if not norm:
        return {"ok": False, "error": "请输入算式或方程"}

    try:
        if "=" in norm:
            left_s, right_s = norm.split("=", 1)
            if not left_s.strip() or not right_s.strip():
                return {"ok": False, "error": "「=」两侧都需要填写内容"}
            lhs = parse_expression(left_s)
            rhs = parse_expression(right_s)
            eq_expr = lhs - rhs
            syms = sorted(eq_expr.free_symbols, key=lambda s: s.name)
            pretty = f"{pretty_expr(lhs)} = {pretty_expr(rhs)}"
            if len(syms) == 0:
                val = sp.N(eq_expr)
                is_true = abs(float(val)) < 1e-12
                return {
                    "ok": True, "kind": "identity", "display": pretty,
                    "result": "成立" if is_true else "不成立",
                    "details": [f"化简：{pretty_expr(sp.simplify(eq_expr))} = 0"],
                }
            if len(syms) > 1:
                names = "、".join(s.name for s in syms)
                return {"ok": False, "error": f"当前仅支持一元方程，检测到 {len(syms)} 个未知数（{names}）"}
            sym = syms[0]
            simplified = sp.simplify(eq_expr)
            try:
                sols = sp.solve(simplified, sym, dict=True)
            except NotImplementedError:
                return {"ok": False, "error": "该方程暂无法求解，请化简后重试"}
            real_sols = []
            complex_sols = []
            for item in sols:
                if sym not in item:
                    continue
                v = item[sym]
                if v.is_real is False or v.has(sp.I):
                    complex_sols.append(v)
                else:
                    real_sols.append(v)
            details = [f"化简：{pretty_expr(simplified)} = 0"]
            if not real_sols:
                if complex_sols:
                    return {"ok": False, "error": "该方程无实数解（存在复数解）", "display": pretty}
                return {"ok": False, "error": "该方程无解", "display": pretty}
            shown = []
            for v in real_sols:
                exact = pretty_expr(v)
                num = fmt_number(sp.N(v, 15), precision)
                shown.append(f"{sym.name} = {exact}" if exact != num else f"{sym.name} = {num}")
                details.append(f"{sym.name} = {num}")
            return {"ok": True, "kind": "equation", "display": pretty, "result": "；".join(shown), "details": details}

        expr = parse_expression(norm)
        syms = sorted(expr.free_symbols, key=lambda s: s.name)
        if syms:
            names = "、".join(s.name for s in syms)
            return {"ok": False, "error": f"表达式含未知数（{names}）；解方程请写成形如 2x+3=7 的等式"}
        val = sp.N(expr, 15)
        if val is sp.zoo or val.has(sp.zoo):
            return {"ok": False, "error": "除零错误：除数不能为 0"}
        if val in (sp.oo, -sp.oo):
            return {"ok": False, "error": "结果无穷大，不是有限实数"}
        fval = complex(val)
        if abs(fval.imag) > 1e-12:
            return {"ok": False, "error": "结果为复数，当前仅支持实数结果"}
        fval = fval.real
        if not math.isfinite(fval):
            return {"ok": False, "error": "结果不是有限实数（请检查除零或函数定义域）"}
        return {
            "ok": True, "kind": "expression", "display": pretty_expr(expr),
            "result": fmt_number(fval, precision), "details": [],
        }
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    except ZeroDivisionError:
        return {"ok": False, "error": "除零错误：除数不能为 0"}
    except Exception as exc:
        msg = str(exc)
        if "complex to float" in msg or "division by zero" in msg.lower() or "divide by zero" in msg.lower():
            return {"ok": False, "error": "除零错误：除数不能为 0"}
        return {"ok": False, "error": f"计算失败：{msg[:80]}"}


# ---------------------------------------------------------------------------
# 工程计算模块定义
# 每项 field: (key, 标签, 单位, 默认值, 提示)
# ---------------------------------------------------------------------------

MODULES = [
    {
        "id": "weight",
        "name": "重量计算",
        "fields": [
            ("L", "长度 L", "mm", "1000", "型材 / 板材 / 棒材长度"),
            ("W", "宽度 W", "mm", "500", "仅板材使用"),
            ("H", "厚度 H", "mm", "20", "仅板材使用"),
            ("D", "直径 / 外径 D", "mm", "50", "圆钢直径 / 圆管外径"),
            ("t", "壁厚 t", "mm", "3", "圆管 / 方管 / 矩形管壁厚"),
            ("B", "方管/矩形管宽 B", "mm", "120", "方管边长 B 或矩形管宽 b1"),
            ("b", "矩形管高 b", "mm", "80", "仅矩形管，即 b2"),
            ("n", "数量", "件", "1", "总重 = 单重 × 数量"),
            ("rho", "材料密度 ρ", "g/cm³", "7.85", "钢 7.85 / 铝 2.70，可自定义"),
        ],
        "choices": [
            ("kind", "计算类型", ["板材", "圆钢", "圆管", "方管", "矩形管", "型材查表"]),
            ("sec_group", "型材类别", list(SECTION_TABLES.keys())),
        ],
    },
    {
        "id": "cylinder",
        "name": "油缸 / 气缸设计计算",
        "fields": [
            ("D", "缸径 D", "mm", "63", "无杆腔作用直径"),
            ("d", "活塞杆径 d", "mm", "32", "需小于缸径 D"),
            ("p", "系统压力 p", "MPa", "10", "1 MPa = 1 N/mm²"),
            ("eta", "油缸效率 η", "", "0.9", "常用 0.85~0.95，默认 0.9"),
            ("Q", "供油流量 Q", "L/min", "25", "用于计算活塞运动速度"),
            ("v", "目标速度 v", "mm/s", "100", "用于反算所需流量"),
            ("F", "目标推力 F", "kN", "20", "用于反算所需缸径"),
            ("Fpull", "目标拉力 F拉", "kN", "15", "用于反算所需杆径"),
        ],
    },
]

WEIGHT_KINDS = ["板材", "圆钢", "圆管", "方管", "矩形管", "型材查表"]
STEEL_RHO = 7.85

# 活塞杆校核默认参数
ROD_DEFAULTS = {
    "d": "32",
    "F": "28.0552",
    "Re": "355",
    "mount": "B",
}


def num(values, key, label, positive=False, nonzero=False, upper=None):
    raw = str(values.get(key, "")).strip()
    if not raw:
        raise ValueError(f"「{label}」不能为空")
    try:
        v = float(raw.replace(",", ""))
    except ValueError:
        raise ValueError(f"「{label}」必须是数字，当前为「{raw}」")
    if not math.isfinite(v):
        raise ValueError(f"「{label}」必须是有限数值")
    if nonzero and v == 0:
        raise ValueError(f"「{label}」不能为 0")
    if positive and v <= 0:
        raise ValueError(f"「{label}」必须大于 0")
    if upper is not None and v > upper:
        raise ValueError(f"「{label}」不能大于 {upper}")
    return v


def row(name, value, unit, formula, precision=4):
    return {"name": name, "value": fmt_number(value, precision), "unit": unit, "formula": formula}


def compute_module(module_id, values, precision=4):
    """计算工程模块；返回 (结果行列表, 错误信息)。"""
    try:
        if module_id == "weight":
            kind = values.get("kind", "板材")
            n = num(values, "n", "数量", positive=True)
            rho = num(values, "rho", "材料密度 ρ", positive=True, upper=30)
            L = num(values, "L", "长度 L", positive=True)
            if kind == "型材查表":
                group = values.get("sec_group", "")
                spec = values.get("sec_spec", "")
                table = SECTION_TABLES.get(group)
                if not table:
                    raise ValueError(f"未知型材类别：{group}")
                if spec not in table:
                    raise ValueError("请先选择型材规格")
                kgm = table[spec] * rho / STEEL_RHO
                area = kgm / 0.00785
                unit_mass = kgm * L / 1000.0
                return [
                    row("型钢规格", spec, "", f"{group}（理论重量参考值）", precision),
                    row("材料密度 ρ", rho, "g/cm³", "按自定义密度折算（表值按 7.85 编制）", precision),
                    row("理论重量", kgm, "kg/m", "表值×ρ/7.85", precision),
                    row("截面积 A", area, "mm²", "理论重量 / 0.00785", precision),
                    row("截面积 A", area / 100.0, "cm²", "A / 100", precision),
                    row("单件质量", unit_mass, "kg", "理论重量 × L/1000", precision),
                    row("总质量", unit_mass * n, "kg", "单件质量 × 数量", precision),
                    row("总质量", unit_mass * n / 1000, "t", "总质量 / 1000", precision),
                ], None

            if kind == "板材":
                W = num(values, "W", "宽度 W", positive=True)
                H = num(values, "H", "厚度 H", positive=True)
                area = W * H
                formula_a = "W·H"
                desc = f"板 {fmt_number(L,precision)}×{fmt_number(W,precision)}×{fmt_number(H,precision)} mm"
                perim = 2 * (W + H)
            elif kind == "圆钢":
                D = num(values, "D", "直径 D", positive=True)
                area = math.pi * D ** 2 / 4
                formula_a = "π·D²/4"
                desc = f"圆钢 Φ{fmt_number(D,precision)}×{fmt_number(L,precision)} mm"
                perim = math.pi * D
            elif kind == "圆管":
                D = num(values, "D", "外径 D", positive=True)
                t = num(values, "t", "壁厚 t", positive=True)
                if 2 * t >= D:
                    raise ValueError("壁厚 t 必须小于外径 D 的一半")
                area = math.pi * t * (D - t)
                formula_a = "π·(D²−(D−2t)²)/4 = π·t·(D−t)"
                desc = f"圆管 Φ{fmt_number(D,precision)}×{fmt_number(t,precision)}×{fmt_number(L,precision)} mm"
                perim = math.pi * D
            elif kind == "方管":
                B = num(values, "B", "方管边长 B", positive=True)
                t = num(values, "t", "壁厚 t", positive=True)
                if 2 * t >= B:
                    raise ValueError("壁厚 t 必须小于方管边长 B 的一半")
                area = B ** 2 - (B - 2 * t) ** 2
                formula_a = "B²−(B−2t)² = 4t·(B−t)"
                desc = f"方管 {fmt_number(B,precision)}×{fmt_number(B,precision)}×{fmt_number(t,precision)}×{fmt_number(L,precision)} mm"
                perim = 4 * B
            elif kind == "矩形管":
                B = num(values, "B", "矩形管宽 B", positive=True)
                b = num(values, "b", "矩形管高 b", positive=True)
                t = num(values, "t", "壁厚 t", positive=True)
                if 2 * t >= min(B, b):
                    raise ValueError("壁厚 t 必须小于矩形管宽/高的一半")
                area = B * b - (B - 2 * t) * (b - 2 * t)
                formula_a = "B·b−(B−2t)(b−2t)"
                desc = f"矩形管 {fmt_number(B,precision)}×{fmt_number(b,precision)}×{fmt_number(t,precision)}×{fmt_number(L,precision)} mm"
                perim = 2 * (B + b)
            else:
                raise ValueError(f"未知计算类型：{kind}")
            vol_mm3 = area * L
            vol_cm3 = vol_mm3 / 1000.0
            kgm = area * rho / 1000.0      # kg/m = A(mm²) × ρ(g/cm³) / 1000
            unit_mass = kgm * L / 1000.0
            return [
                row("规格", desc, "", formula_a, precision),
                row("材料密度 ρ", rho, "g/cm³", "常用材料自动填，可直接改", precision),
                row("截面积 A", area, "mm²", formula_a, precision),
                row("截面积 A", area / 100.0, "cm²", "A / 100", precision),
                row("理论重量", kgm, "kg/m", "A·ρ/1000", precision),
                row("每米外表面积", perim / 1000.0, "m²/m", "周长/1000", precision),
                row("单件体积 V", vol_cm3, "cm³", "A·L/1000", precision),
                row("单件质量", unit_mass, "kg", "理论重量 × L/1000", precision),
                row("总质量", unit_mass * n, "kg", "单件质量 × 数量", precision),
                row("总质量", unit_mass * n / 1000, "t", "总质量 / 1000", precision),
            ], None

        if module_id == "cylinder":
            D = num(values, "D", "缸径 D", positive=True)
            d = num(values, "d", "活塞杆径 d", positive=True)
            p = num(values, "p", "系统压力 p", positive=True)
            eta = num(values, "eta", "油缸效率 η", positive=True, upper=1)
            Q = num(values, "Q", "供油流量 Q", positive=True)
            v = num(values, "v", "目标速度 v", positive=True)
            F = num(values, "F", "目标推力 F", positive=True)
            Fpull = num(values, "Fpull", "目标拉力 F拉", positive=True)
            if d >= D:
                raise ValueError("活塞杆径 d 必须小于缸径 D")
            a1 = math.pi * D ** 2 / 4
            a2 = math.pi * (D ** 2 - d ** 2) / 4
            a3 = math.pi * d ** 2 / 4
            f_push = p * a1 * eta          # N
            f_pull = p * a2 * eta          # N
            f_diff = p * a3 * eta          # N，差动/活塞杆面积作用力
            v_push = Q * 1e6 / (60 * a1)   # mm/s  (L/min -> mm³/s = Q*1e6/60)
            v_pull = Q * 1e6 / (60 * a2)
            q_push = a1 * v * 60 / 1e6     # L/min
            q_pull = a2 * v * 60 / 1e6
            d_req = math.sqrt(4 * F * 1000 / (math.pi * p * eta))
            inner = D ** 2 - 4 * Fpull * 1000 / (math.pi * p * eta)
            d_req_pull = math.sqrt(inner) if inner >= 0 else None
            out = [
                row("无杆腔面积 A1", a1, "mm²", "π·D²/4", precision),
                row("有杆腔面积 A2", a2, "mm²", "π·(D²−d²)/4", precision),
                row("面积比 φ", a1 / a2, "", "A1/A2", precision),
                row("伸出推力 F推", f_push, "N", "p·A1·η", precision),
                row("伸出推力 F推", f_push / 1000, "kN", "p·A1·η/1000", precision),
                row("缩回拉力 F拉", f_pull, "N", "p·A2·η", precision),
                row("缩回拉力 F拉", f_pull / 1000, "kN", "p·A2·η/1000", precision),
                row("差动作用力 F差", f_diff / 1000, "kN", "p·πd²/4·η/1000", precision),
                row("伸出速度 v推", v_push, "mm/s", "Q·10⁶/(60·A1)", precision),
                row("缩回速度 v拉", v_pull, "mm/s", "Q·10⁶/(60·A2)", precision),
                row("伸出所需流量 Q推", q_push, "L/min", "A1·v·60/10⁶", precision),
                row("缩回所需流量 Q拉", q_pull, "L/min", "A2·v·60/10⁶", precision),
                row("反算所需缸径 D", d_req, "mm", "√(4·F/(π·p·η))", precision),
                row("反算最大杆径 d", d_req_pull if d_req_pull is not None else "无解", "mm" if d_req_pull is not None else "", "√(D²−4·F拉/(π·p·η))", precision),
            ]
            # 手册理论值对照（η=1）
            spec = get_spec(values.get("spec_id", ""))
            if spec:
                ref_p = p
                fp_ref, fl_ref = manual_forces(spec, p)
                if fp_ref is None:
                    fp_ref = p * a1 / 1000.0
                    fl_ref = p * a2 / 1000.0
                    src = f"按当前 p={fmt_number(p,precision)} MPa 理论值（η=1）"
                else:
                    src = f"{spec['series']} 手册理论值（p={fmt_number(ref_p,precision)} MPa, η=1）"
                out.append(row("手册参考推力（理论）", fp_ref, "kN", src, precision))
                out.append(row("手册参考拉力（理论）", fl_ref, "kN", src, precision))
                if spec.get("max_stroke"):
                    out.append(row("手册最大行程", spec["max_stroke"], "mm", f"{spec['id']} 样本值", precision))
            else:
                out.append(row("理论推力（η=1）", p * a1 / 1000, "kN", f"p·A1/1000（p={fmt_number(p,precision)} MPa）", precision))
                out.append(row("理论拉力（η=1）", p * a2 / 1000, "kN", f"p·A2/1000（p={fmt_number(p,precision)} MPa）", precision))
            return out, None

        raise ValueError(f"未知计算模块：{module_id}")
    except ValueError as exc:
        return [], str(exc)
    except Exception as exc:
        return [], f"计算失败：{str(exc)[:100]}"


# ---------------------------------------------------------------------------
# 手册规格检索
# ---------------------------------------------------------------------------

def get_spec(spec_id):
    for s in CYLINDER_SPECS:
        if s["id"] == spec_id:
            return s
    return None


def manual_forces(spec, pressure=None):
    """按规格条目与压力返回 (理论推力kN, 理论拉力kN)；无对应压力返回 (None, None)。"""
    if spec.get("press_table"):
        p = pressure if pressure is not None else spec["p"]
        for pp, (fp, fl) in spec["press_table"]:
            if abs(pp - p) < 1e-6:
                return fp, fl
        return None, None
    return spec.get("f_push"), spec.get("f_pull")


def filter_specs(series="全部", keyword=""):
    kw = keyword.strip().lower()
    out = []
    for s in CYLINDER_SPECS:
        if series != "全部" and s["series"] != series:
            continue
        if kw and kw not in s["id"].lower() and kw not in s["series"].lower():
            continue
        out.append(s)
    return out


# ---------------------------------------------------------------------------
# 活塞杆允许伸出长度（欧拉 / 提特玛亚分段，铰接导向，v=3.5）
# ---------------------------------------------------------------------------

def compute_rod_length(values, precision=4):
    """给定推力反算允许伸出长度。values: d(mm), F(kN), Re(MPa), mount(A/B/C), max_stroke(可选 mm)。"""
    try:
        d = num(values, "d", "活塞杆径 d", positive=True)
        F_kn = num(values, "F", "校核推力 F", positive=True)
        Re = num(values, "Re", "杆材屈服强度 R_e", positive=True)
        mount = str(values.get("mount", "B")).strip().upper()
        if mount not in ROD_MOUNT_K:
            raise ValueError(f"未知安装方式：{mount}")
        F = F_kn * 1000.0  # N
        E, v = ROD_E, ROD_V
        lambda_g = math.pi * math.sqrt(E / (0.8 * Re))
        f_max = math.pi * d ** 2 * (335.0 / (4 * v))
        if F > f_max:
            return {
                "ok": False,
                "error": f"推力 {fmt_number(F_kn,precision)} kN 超过 d={fmt_number(d,precision)} mm 杆在 v=3.5 下的极限 "
                         f"{fmt_number(f_max/1000,precision)} kN，安全系数不足，需加大杆径或降低推力",
            }
        lambda_t = (335.0 - 4 * v * F / (math.pi * d ** 2)) / 0.62
        if lambda_t <= lambda_g:
            branch = "提特玛亚（中粗杆）"
            formula = "F = d²π(335−0.62λ)/(4v)"
            L_K = lambda_t * d / 4.0
        else:
            branch = "欧拉（细长杆）"
            formula = "F = π²EI/(v·L_K²)"
            L_K = (d ** 2 / 8.0) * math.sqrt(math.pi ** 3 * E / (v * F))
        lam = 4 * L_K / d
        k = ROD_MOUNT_K[mount]
        L = L_K / k
        rows = [
            row("分界细长比 λg", lambda_g, "", "π·√(E/(0.8·R_e))", precision),
            row("实际细长比 λ", lam, "", "4·L_K/d", precision),
            row("选用公式", branch, "", formula, precision),
            row("自由曲屈长度 L_K", L_K, "mm", "由给定推力反解", precision),
            row(f"允许伸出长度 L（{mount}型）", L, "mm", f"L_K/{fmt_number(k,2)}", precision),
            row("该杆径极限推力", f_max / 1000, "kN", "335·πd²/(4v)", precision),
            row("安装方式", ROD_MOUNT_LABEL[mount], "", "资料 A/B/C 定义", precision),
        ]
        max_stroke = str(values.get("max_stroke", "")).strip()
        if max_stroke:
            ms = num({"max_stroke": max_stroke}, "max_stroke", "手册最大行程", positive=True)
            rows.append(row("手册最大行程", ms, "mm", "油缸样本值", precision))
            rows.append(row("建议行程上限", min(L, ms), "mm", "min(允许伸出长度, 手册最大行程)", precision))
        warning = ""
        if not (300 <= Re <= 420):
            warning = (f"注意：资料中提特玛亚常数 335/0.62 系按约 355 MPa 级钢标定（反解 R_e≈353 MPa）；"
                       f"当前 R_e={fmt_number(Re,0)} MPa，λg={fmt_number(lambda_g,2)}，公式适用性请自行核对")
        return {
            "ok": True, "rows": rows, "warning": warning, "branch": branch,
            "L_K": L_K, "L": L, "lambda": lam, "lambda_g": lambda_g, "k": k,
        }
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "error": f"杆长计算失败：{str(exc)[:100]}"}


def compute_rod_manual(values, precision=4):
    """手工计算：按力士乐弯曲计算资料的两条公式，全参数代入并列出双式结果。

    values: mode("F_to_L" | "L_to_F"), E(N/mm²), I(mm⁴, 留空按 πd⁴/64),
            v(安全系数), Re(MPa), d(mm), F(kN), L_K(mm), mount(A/B/C)。
    """
    try:
        mode = str(values.get("mode", "F_to_L"))
        E = num(values, "E", "弹性模量 E", positive=True)
        v = num(values, "v", "安全系数 v", positive=True)
        d = num(values, "d", "活塞杆径 d", positive=True)
        Re = num(values, "Re", "屈服强度 R_e", positive=True)
        mount = str(values.get("mount", "B")).strip().upper()
        if mount not in ROD_MOUNT_K:
            raise ValueError(f"未知安装方式：{mount}")
        i_raw = str(values.get("I", "")).strip()
        I_auto = math.pi * d ** 4 / 64.0
        I = num(values, "I", "截面惯性矩 I", positive=True) if i_raw else I_auto
        lambda_g = math.pi * math.sqrt(E / (0.8 * Re))
        lambda_max_t = 335.0 / 0.62   # 提特玛亚式 F_T=0 的细长比上限 ≈540.32

        rows = [
            row("分界细长比 λg", lambda_g, "", "π·√(E/(0.8·R_e))", precision),
            row("惯性矩 I", f"{I:.2f}".rstrip("0").rstrip("."), "mm⁴", "手工输入" if i_raw else "π·d⁴/64 ≈ 0.0491·d⁴", precision),
            row("安装系数 k", ROD_MOUNT_K[mount], "", f"{mount} 型：L_K = {fmt_number(ROD_MOUNT_K[mount],2)}·L", precision),
        ]
        warning = ""
        if i_raw and abs(I / I_auto - 1) > 0.01:
            warning = (f"手工 I 与由 d={fmt_number(d,precision)} mm 推出的 πd⁴/64={fmt_number(I_auto,2)} mm⁴ "
                       f"相差 {fmt_number((I/I_auto-1)*100,2)}%，请核对是否对应非实心圆截面")
        if not (300 <= Re <= 420):
            warning = (warning + "\n" if warning else "") + (
                f"资料中提特玛亚常数 335/0.62 系按约 355 MPa 级钢标定（反解 R_e≈353 MPa）；"
                f"当前 R_e={fmt_number(Re,0)} MPa，λg={fmt_number(lambda_g,2)}，公式适用性请自行核对")

        if mode == "F_to_L":
            F = num(values, "F", "校核推力 F", positive=True) * 1000.0
            Lk_e = math.pi * math.sqrt(E * I / (v * F))
            lam_e = 4 * Lk_e / d
            lam_t = (335.0 - 4 * v * F / (math.pi * d ** 2)) / 0.62
            Lk_t = lam_t * d / 4.0 if lam_t > 0 else None
            rows.append(row("① 欧拉式反解 L_K", Lk_e, "mm", "π·√(E·I/(v·F))", precision))
            rows.append(row("   对应细长比 λ_E", lam_e, "", "4·L_K,E/d", precision))
            if Lk_t is not None:
                rows.append(row("② 提特玛亚式反解 L_K", Lk_t, "mm", "λ_T·d/4，λ_T=(335−4vF/(πd²))/0.62", precision))
                rows.append(row("   对应细长比 λ_T", lam_t, "", "4·L_K,T/d", precision))
            else:
                rows.append(row("② 提特玛亚式反解 L_K", "无解", "", f"F 超过 λ=0 极限 {fmt_number(math.pi*d**2*335/(4*v)/1000,precision)} kN", precision))
            if lam_e > lambda_g:
                branch, L_K = "欧拉（细长杆，λ>λg）", Lk_e
                formula = "F = π²·E·I/(v·L_K²)"
            elif Lk_t is not None and lam_t <= lambda_g:
                branch, L_K = "提特玛亚（中粗杆，λ≤λg）", Lk_t
                formula = "F = d²·π·(335−0.62·λ)/(4·v)"
            else:
                branch, L_K = "欧拉（λ>λg，两式无一致交点，请核对参数）", Lk_e
                formula = "F = π²·E·I/(v·L_K²)"
                warning = (warning + "\n" if warning else "") + "两式在给定参数下无自洽交点，请核对 R_e / I / d / v"
            rows.append(row("选用公式", branch, "", formula, precision))
            rows.append(row("允许自由压曲长度 L_K", L_K, "mm", "按细长比 λ 与 λg 判定", precision))
            for mk, kk in ROD_MOUNT_K.items():
                rows.append(row(f"允许伸出长度 L（{mk}型）", L_K / kk, "mm", f"L_K/{fmt_number(kk,2)}", precision))
            f_e = math.pi ** 2 * E * I / (v * Lk_e ** 2) / 1000.0
            f_t = d ** 2 * math.pi * (335.0 - 0.62 * lam_e) / (4 * v) / 1000.0
            return {"ok": True, "mode": mode, "rows": rows, "branch": branch,
                    "lambda_g": lambda_g, "lambda": lam_e, "I": I,
                    "f_e": f_e, "f_t": f_t, "k": ROD_MOUNT_K[mount],
                    "warning": warning, "L_K": L_K}
        elif mode == "L_to_F":
            L_K = num(values, "L_K", "自由压曲长度 L_K", positive=True)
            lam = 4 * L_K / d
            f_e = math.pi ** 2 * E * I / (v * L_K ** 2) / 1000.0   # kN
            f_t = d ** 2 * math.pi * (335.0 - 0.62 * lam) / (4 * v) / 1000.0
            rows.append(row("实际细长比 λ", lam, "", "4·L_K/d", precision))
            rows.append(row("① 欧拉式允许推力", f_e, "kN", "π²·E·I/(v·L_K²)/1000", precision))
            if f_t > 0:
                rows.append(row("② 提特玛亚式允许推力", f_t, "kN", "d²·π·(335−0.62·λ)/(4·v)/1000", precision))
            else:
                rows.append(row("② 提特玛亚式允许推力", "无解", "", f"λ>{fmt_number(lambda_max_t,2)} 时该式为负", precision))
            if lam > lambda_g:
                branch, F_allow = "欧拉（细长杆，λ>λg）", f_e
                formula = "F = π²·E·I/(v·L_K²)"
            else:
                branch, F_allow = "提特玛亚（中粗杆，λ≤λg）", max(f_t, 0.0)
                formula = "F = d²·π·(335−0.62·λ)/(4·v)"
                if f_t <= 0:
                    warning = (warning + "\n" if warning else "") + "提特玛亚式给出负推力，该细长比下无有效承载"
            rows.append(row("选用公式", branch, "", formula, precision))
            rows.append(row("允许推力 F", F_allow, "kN", "按细长比 λ 与 λg 判定", precision))
            rows.append(row("对应伸出长度 L（当前安装）", L_K / ROD_MOUNT_K[mount], "mm",
                            f"L_K/{fmt_number(ROD_MOUNT_K[mount],2)}", precision))
            return {"ok": True, "mode": mode, "rows": rows, "branch": branch,
                    "lambda": lam, "lambda_g": lambda_g, "I": I,
                    "f_e": f_e, "f_t": f_t, "k": ROD_MOUNT_K[mount],
                    "warning": warning, "F_allow": F_allow}
        raise ValueError(f"未知手工计算方向：{mode}")
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "error": f"手工计算失败：{str(exc)[:100]}"}


# ---------------------------------------------------------------------------
# 配置与历史
# ---------------------------------------------------------------------------

VALID_TABS = ["formula"] + [m["id"] for m in MODULES]


class ConfigStore:
    def __init__(self):
        self.path = os.path.join(data_dir(), "calc_config.json")
        self.data = {
            "precision": 4,
            "hotkeys": dict(DEFAULT_HOTKEYS),
            "mini_topmost": True,
            "mini_alpha": 0.85,
            "mini_pos": [240, 160],
            "last_module": "formula",
        }
        self.load()

    def load(self):
        try:
            if os.path.exists(self.path):
                with open(self.path, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                if isinstance(saved, dict):
                    if saved.get("precision") in (2, 3, 4, 6):
                        self.data["precision"] = saved["precision"]
                    if isinstance(saved.get("hotkeys"), dict):
                        for k in DEFAULT_HOTKEYS:
                            v = saved["hotkeys"].get(k)
                            if isinstance(v, str) and v.strip():
                                self.data["hotkeys"][k] = v.strip()
                    lm = saved.get("last_module", "formula")
                    self.data["last_module"] = lm if lm in VALID_TABS else "formula"
                    a = saved.get("mini_alpha", 0.85)
                    if isinstance(a, (int, float)):
                        self.data["mini_alpha"] = min(1.0, max(0.5, float(a)))
                    pos = saved.get("mini_pos")
                    if isinstance(pos, (list, tuple)) and len(pos) == 2 and all(isinstance(x, (int, float)) for x in pos):
                        self.data["mini_pos"] = [int(pos[0]), int(pos[1])]
        except Exception:
            pass

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except OSError:
            pass


class HistoryStore:
    def __init__(self):
        self.path = os.path.join(data_dir(), "calc_history.json")
        self.records = []
        self.load()

    def load(self):
        try:
            if os.path.exists(self.path):
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    self.records = data[-500:]
        except Exception:
            self.records = []

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.records[-500:], f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def add(self, kind, expression, result, module=""):
        self.records.append({
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "kind": kind,
            "module": module,
            "input": expression,
            "result": result,
        })
        self.records = self.records[-500:]
        self.save()

    def clear(self):
        self.records = []
        self.save()

    def export_csv(self, path):
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["时间", "类型", "模块", "输入", "结果"])
            for r in self.records:
                writer.writerow([r["time"], r["kind"], r.get("module", ""), r["input"], r["result"]])
