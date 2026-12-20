# -*- coding: utf-8 -*-
"""Ядро расчёта зубчатой передачи для браузерной версии (Pyodide).

Тот же алгоритм, что в 3 page_evolv.ipynb, но на чистом numpy (без pandas и
matplotlib): вход — параметры, выход — массивы показателей, статусы строк,
лучший вариант. Файл подгружается страницей calc.html; при правке ноутбука
синхронизируйте с ним этот файл.
"""
import json

import numpy as np

V_LIMITS = {  # [класс][вид]: допустимая окружная скорость, м/с («4 Лист.pdf», стр.1)
    6: {"цил_прям": 20.0, "цил_коз": 35.0, "кон_прям": 12.0, "кон_коз": 25.0},
    7: {"цил_прям": 15.0, "цил_коз": 25.0, "кон_прям": 8.0, "кон_коз": 16.0},
    8: {"цил_прям": 6.0, "цил_коз": 10.0, "кон_прям": 4.0, "кон_коз": 8.0},
    9: {"цил_прям": 2.0, "цил_коз": 4.0, "кон_прям": 1.5, "кон_коз": 3.0},
}
EPS_MIN = {6: 1.30, 7: 1.20, 8: 1.10, 9: 1.05}
SA_BY_PURPOSE = {"Силовые": 0.20, "Скоростные": 0.40, "Отсчётные": 0.45}
PURPOSE_RULE = {"Силовые": "max", "Скоростные": "lambda", "Отсчётные": "min"}
MECH_CLASS = {  # назначение механизма -> диапазон степеней точности («4 Лист.pdf», стр.2)
    "Измерительные колеса": (3, 6),
    "Редукторы турбин и турбомашин": (3, 6),
    "Станки металло режущие": (3, 7),
    "Пассажирский ж.-д. подвижный состав": (4, 8),
    "Товарный ж.-д. подвижный состав": (5, 9),
    "Легковые автомобили": (6, 9),
    "Грузовые автомобили": (7, 10),
    "Тракторы": (8, 11),
    "Редукторы общего назначения": (7, 9),
    "Зубчатые колеса прокатных станов": (8, 10),
    "Шахтные лебедки": (8, 11),
    "Крановые механизмы": (8, 12),
    "Сельскохозяйственные машины": (9, 12),
}


def run(p):
    z1, z2, m, n = float(p["z1"]), float(p["z2"]), float(p["m"]), float(p["n"])
    alf = float(p["alf"])
    kind, purpose, mech = p["kind"], p["purpose"], p["mech"]
    beta_in, p4 = float(p["beta"]), float(p["p4"])

    # окружная скорость и косозубость
    v_ms = np.pi * (m * z1) / 1000.0 * n / 60.0
    helical = v_ms > V_LIMITS[9][kind_key(kind, False)]
    beta_deg = 0.0 if (kind == "Цилиндрическая" and not helical) else beta_in

    # классы точности
    class_v = None
    for k in (6, 7, 8, 9):
        if v_ms <= V_LIMITS[k][kind_key(kind, helical)]:
            class_v = k
            break
    class_mech = MECH_CLASS[mech][0]
    class_final = min(class_v, class_mech) if class_v else 9
    eps_limit = EPS_MIN.get(class_final, EPS_MIN[6])
    sa_allow = SA_BY_PURPOSE[purpose]

    # геометрия
    ha, c = 1.0, 0.25
    beta_rad = np.deg2rad(beta_deg)
    alf_rad = np.deg2rad(alf)
    mt = m / np.cos(beta_rad)
    a_t = np.arctan(np.tan(alf_rad) / np.cos(beta_rad))
    a_t_deg = np.rad2deg(a_t)
    hat = ha * np.cos(beta_rad)
    ct = c * np.cos(beta_rad)
    r1, r2 = mt * z1 / 2.0, mt * z2 / 2.0
    rb1, rb2 = mt * z1 * np.cos(a_t) / 2.0, mt * z2 * np.cos(a_t) / 2.0

    x2 = 0.0 if z2 > 30 else (0.5 if 10 <= z1 <= 30 else -0.3)
    x1m = np.arange(0.0, 16.0 + p4 / 2, p4)
    x1 = x1m / mt
    z_min = 2.0 * ha / np.sin(alf_rad) ** 2 * np.cos(beta_rad) ** 3
    x_min = ha * (z_min - z1) / z_min

    def safe_acos(v):
        return np.arccos(np.clip(v, -1.0, 1.0))

    inv = (np.tan(a_t) - a_t + 2.0 * (x2 + x1) * np.tan(a_t) / (z1 + z2))
    ang_y1 = 76.44 * inv**0.3189 * np.pi / 180.0
    y1 = (z1 / 2.0 + z2 / 2.0) * (np.cos(a_t) / np.cos(ang_y1) - 1.0)
    dy = x1 + x2 - y1
    rw1 = mt * z1 * np.cos(a_t) / (2.0 * np.cos(ang_y1))
    inv2 = (np.tan(a_t) - a_t_deg * 3.14 / 180.0
            + 2.0 * (x2 + x1) * np.tan(a_t_deg * 3.14 / 180.0) / (z1 + z2))
    ang_rw2 = 76.44 * inv2**0.3189 * np.pi / 180.0
    rw2 = mt * z2 * np.cos(a_t) / (2.0 * np.cos(ang_rw2))
    aw = rw1 + rw2
    ra1 = mt * (z1 / 2.0 + hat + x1 - dy)
    ra2 = mt * (z2 / 2.0 + hat + x2 - dy)
    h = mt * (2.0 * hat + ct - dy)
    s1 = mt * (np.pi / 2.0 + 2.0 * x1 * np.tan(a_t))
    a_wt_deg = 77.1 * ((np.tan(a_t_deg * 3.14 / 180.0) - a_t_deg * 3.14 / 180.0)
                       + 2.0 * (x2 + x1) * np.tan(a_t_deg * 3.14 / 180.0)
                       / (z1 + z2)) ** 0.3214
    a_wt = np.deg2rad(a_wt_deg)
    sa1 = 2.0 * ra1 * (s1 / (2.0 * r1) + np.tan(a_t) - a_t
                       - np.tan(safe_acos(rb1 / ra1)) + safe_acos(rb1 / ra1))
    eps_alpha = (z1 / (2.0 * np.pi) * (np.tan(safe_acos(rb1 / ra1)) - np.tan(a_wt))
                 + z2 / (2.0 * np.pi) * (np.tan(safe_acos(rb2 / ra2)) - np.tan(a_wt)))
    eps_gamma = eps_alpha + 2.0 * np.sin(beta_deg * 3.14 / 180.0) / 3.14
    lambda1 = (z2 * (np.tan(safe_acos(rb2 / ra2)) - np.tan(a_wt)) * (1.0 + z1 / z2)
               / ((z1 + z2) * np.tan(a_wt) - z2 * np.tan(safe_acos(rb2 / ra2))))
    lambda2 = (z1 * (np.tan(safe_acos(rb1 / ra1)) - np.tan(a_wt)) * (1.0 + z1 / z2)
               / ((z1 + z2) * np.tan(a_wt) - z1 * np.tan(safe_acos(rb1 / ra1))))
    sa1_m = sa1 / mt
    abs_diff = np.abs(lambda1 - lambda2)
    theta = 2.0 * (z1 + z2) / (z1 * z2 * np.tan(a_wt) * np.cos(a_t))

    # отсев и выбор лучшего
    hard = (x1 >= x_min) & (sa1_m >= sa_allow) & (eps_gamma >= eps_limit)
    reasons = []
    for i in range(len(x1m)):
        r = []
        if x1[i] < x_min:
            r.append("подрезание")
        if sa1_m[i] < sa_allow:
            r.append("sa1/m < [sa]/m")
        if eps_gamma[i] < eps_limit:
            r.append("eps_gamma < [eps_alpha(eps_gamma)]")
        reasons.append(", ".join(r))

    rule = PURPOSE_RULE[purpose]
    suit = np.where(hard)[0]
    best = None
    if len(suit):
        if rule == "min":
            best = int(suit[np.argmin(x1m[suit])])
        elif rule == "max":
            best = int(suit[np.argmax(x1m[suit])])
        else:
            best = int(suit[np.argmin(abs_diff[suit])])

    cols = ["x1m", "x1", "eps_alpha", "eps_gamma", "sa1_m", "lambda1",
            "lambda2", "abs_lambda_diff", "theta", "aw"]
    data = {"x1m": x1m, "x1": x1, "eps_alpha": eps_alpha, "eps_gamma": eps_gamma,
            "sa1_m": sa1_m, "lambda1": lambda1, "lambda2": lambda2,
            "abs_lambda_diff": abs_diff, "theta": theta, "aw": aw}
    return {
        "columns": cols,
        "data": {k: v.tolist() for k, v in data.items()},
        "hard": hard.tolist(),
        "reasons": reasons,
        "best": best,
        "meta": {
            "v": float(v_ms), "helical": bool(helical), "beta": float(beta_deg),
            "class_v": class_v, "class_mech": class_mech,
            "class_final": int(class_final), "eps_limit": float(eps_limit),
            "sa_allow": float(sa_allow), "x_min": float(x_min), "rule": rule,
        },
    }


def kind_key(kind, helical):
    base = "цил" if kind == "Цилиндрическая" else "кон"
    return base + ("_коз" if helical else "_прям")


def run_json(params_json):
    return json.dumps(run(json.loads(params_json)))