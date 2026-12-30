# ==========================================
# 足球球员评分看板 (Plotly 邮箱登录+系数加成+双模式展示卡)
# ==========================================
import streamlit as st
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime
from supabase import create_client, Client
import re
import base64
import html

# ==========================================
# 1. 核心逻辑：评级函数与公共色系
# ==========================================
RANK_COLOR_MAP = {
    "X": "#e033ff", "S+": "#ff0000", "S": "#ff333b", "S-": "#ff646a",
    "A+": "#ff6200", "A": "#ff8529", "A-": "#ffa85c", "B+": "#40b8b8",
    "B": "#3098c8", "B-": "#2078c0", "C+": "#d4d020", "C": "#b0d840",
    "C-": "#80cc60", "D+": "#00a829", "D": "#28c24f", "D-": "#52d874",
    "E+": "#ffaa00", "E": "#ffc033", "E-": "#ffd770", "F": "#4058a8",
    "G": "#604898", "H": "#703878"
}

TAG_CATEGORIES = ["极特殊", "地位", "特点", "位置"]
RANK_OPTIONS = list(RANK_COLOR_MAP.keys())

def score_to_rank(score):
    score = float(score)
    if score >= 11: return "X"
    elif score >= 10.5: return "S+"
    elif score >= 10.0: return "S"
    elif score >= 9.5: return "S-"
    elif score >= 9.0: return "A+"
    elif score >= 8.5: return "A"
    elif score >= 8.0: return "A-"
    elif score >= 7.5: return "B+"
    elif score >= 7.0: return "B"
    elif score >= 6.5: return "B-"
    elif score >= 6.0: return "C+"
    elif score >= 5.5: return "C"
    elif score >= 5.0: return "C-"
    elif score >= 4.5: return "D+"
    elif score >= 4.0: return "D"
    elif score >= 3.5: return "D-"
    elif score >= 3.0: return "E+"
    elif score >= 2.5: return "E"
    elif score >= 2.0: return "E-"
    elif score >= 1.5: return "F"
    elif score >= 1.0: return "G"
    else: return "H"

def total_score_to_rank(total_score):
    total_score = float(total_score)
    if total_score >= 590: return "球王级"
    elif total_score >= 530: return "殿堂级"
    elif total_score >= 480: return "历史级"
    elif total_score >= 420: return "世界级"
    elif total_score >= 360: return "洲际级"
    elif total_score >= 280: return "国脚级"
    else: return "职业"

def compact_html(html_str: str) -> str:
    return " ".join(line.strip() for line in str(html_str).splitlines() if line.strip())

def hex_to_rgba(hex_color, alpha=0.7):
    hex_color = str(hex_color).lstrip('#')
    if len(hex_color) == 3:
        hex_color = ''.join([c * 2 for c in hex_color])
    try:
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
        return f"rgba({r}, {g}, {b}, {alpha})"
    except Exception:
        return f"rgba(212, 175, 55, {alpha})"

def file_to_data_uri(uploaded_file):
    if uploaded_file is None:
        return ""
    bytes_data = uploaded_file.getvalue()
    b64 = base64.b64encode(bytes_data).decode("utf-8")
    mime = uploaded_file.type or "image/png"
    return f"data:{mime};base64,{b64}"

def get_default_card_profile(player_name="", position_text=""):
    return {
        "_schema_v": 4,
        "season": "",
        "card_number": "",
        "english_name": "",
        "subtitle": "",
        "position_text": position_text,
        "pa_text": "PA",
        "club_name": "",
        "nation_name": "",
        "tags": [],
        "brief_intro": "",
        "story": "",
        "photo_url": "",
        "club_badge_url": "",
        "nation_badge_url": "",
        "card_border_color": "#d4af37",
        "card_bg_url": "",
    }

def ensure_card_profile(data):
    if not isinstance(data, dict):
        return get_default_card_profile()
    cp = data.get("card_profile")
    if not isinstance(cp, dict):
        cp = get_default_card_profile(data.get("player_name", ""))
        data["card_profile"] = cp
    else:
        default_cp = get_default_card_profile(data.get("player_name", ""))
        if cp.get("_schema_v", 1) < 2:
            if cp.get("season") == "2014-15":
                cp["season"] = ""
            if str(cp.get("card_number", "")) == "10":
                cp["card_number"] = ""
            if cp.get("subtitle") == "核心灵魂":
                cp["subtitle"] = ""
            if cp.get("position_text") == "RW / F9":
                cp["position_text"] = ""
        if cp.get("_schema_v", 1) < 3:
            if isinstance(cp.get("tags"), list):
                cp["tags"] = [
                    t for t in cp["tags"]
                    if isinstance(t, dict) and str(t.get("text", "")).strip() not in ("", "位置待定")
                ]
        if cp.get("_schema_v", 1) < 4:
            if not cp.get("card_border_color"):
                cp["card_border_color"] = "#d4af37"
            if "card_bg_url" not in cp:
                cp["card_bg_url"] = ""
        cp["_schema_v"] = 4
        for k, v in default_cp.items():
            if k == "tags" and k in cp and isinstance(cp[k], list):
                continue
            cp.setdefault(k, v)
        cp.pop("card_tier", None)
    return cp

# ==========================================
# 2. Supabase 初始化与邮箱登录
# ==========================================
@st.cache_resource
def init_supabase() -> Client:
    url = st.secrets.get("SUPABASE_URL")
    key = st.secrets.get("SUPABASE_KEY")
    if not url or not key:
        st.error("⚠️ 未找到 Supabase 密钥，请检查 Streamlit Secrets 配置！")
        st.stop()
    return create_client(url, key)

supabase = init_supabase()

if "sb_session" not in st.session_state:
    st.markdown("## 🔐 欢迎来到足球球员评分看板")
    st.info("💡 **为了让您的历史记录永久保存且不丢失，请先登录或注册。** (随便填一个常用的邮箱和密码即可)")
    
    with st.form("auth_form"):
        email = st.text_input("邮箱 (Email)")
        password = st.text_input("密码 (Password)", type="password")
        
        col1, col2 = st.columns(2)
        submit_login = col1.form_submit_button("登录", type="primary", use_container_width=True)
        submit_register = col2.form_submit_button("注册", use_container_width=True)
        
        if submit_login:
            try:
                res = supabase.auth.sign_in_with_password({"email": email, "password": password})
                st.session_state.sb_session = res.session
                st.rerun()
            except Exception as e:
                st.error(f"登录失败: {e}")
        elif submit_register:
            try:
                res = supabase.auth.sign_up({"email": email, "password": password})
                st.success("注册成功！请点击左侧的‘登录’按钮直接登录。")
            except Exception as e:
                st.error(f"注册失败: {e}")
    st.stop()

# ==========================================
# 3. 维度与大类定义
# ==========================================
ABILITY_GROUPS = [
    ["短传衔接", "长传转移", "直塞", "传中", "弧线球", "外脚背", "高压出球"],
    ["第一脚触球", "触球精度", "控球能力", "护球", "逆足均衡度"],
    ["出球视野/创造力", "瞬间反应", "空间感知与预判", "比赛阅读能力"],
    ["常规射门", "不停球射门", "挑射", "远射", "凌空触球", "射门力量", "点球", "任意球"],
    ["头球攻门", "解围"],
    ["盘带过人", "推进突破", "变向灵活性", "跑位", "无球进攻嗅觉", "越位意识"],
    ["一对一盯防", "抢断", "铲球", "线路封堵", "内收补位意识", "防守选位"],
    ["绝对速度", "爆发速度", "加速摆脱", "回追防守", "弹跳/制空", "主动对抗", "被动对抗", "体能耐力"],
    ["稳定性", "大场面属性", "赛场情绪"]
]

DEFAULT_ABILITIES = [item for group in ABILITY_GROUPS for item in group]

DIM_TO_GROUP = {}
for group in ABILITY_GROUPS:
    for dim in group:
        DIM_TO_GROUP[dim] = tuple(group)

# ==========================================
# 4. 各位置权重预设库
# ==========================================
POSITION_PRESETS = {
    "中后卫 (CB)": {
        "短传衔接": 1.2, "长传转移": 1.7, "直塞": 1.0, "传中": 1.0, "弧线球": 1.0, "外脚背": 1.0, "高压出球": 1.7,
        "第一脚触球": 1.2, "触球精度": 1.0, "控球能力": 1.0, "护球": 1.7, "逆足均衡度": 1.0,
        "出球视野/创造力": 1.0, "瞬间反应": 1.2, "空间感知与预判": 1.7, "比赛阅读能力": 1.7,
        "常规射门": 1.0, "不停球射门": 1.0, "挑射": 1.0, "远射": 1.0, "凌空触球": 1.0, "射门力量": 1.0, "点球": 1.0, "任意球": 1.0,
        "头球攻门": 1.4, "解围": 1.4,
        "盘带过人": 1.0, "推进突破": 1.4, "变向灵活性": 1.0, "跑位": 1.0, "无球进攻嗅觉": 1.0, "越位意识": 1.4,
        "一对一盯防": 1.4, "抢断": 1.2, "铲球": 1.2, "线路封堵": 1.4, "内收补位意识": 1.4, "防守选位": 1.4,
        "绝对速度": 1.2, "爆发速度": 1.0, "加速摆脱": 1.0, "回追防守": 1.2, "弹跳/制空": 1.4, "主动对抗": 1.4, "被动对抗": 1.4, "体能耐力": 1.2,
        "稳定性": 1.4, "大场面属性": 1.0, "赛场情绪": 1.0
    },
    "边后卫 (FB)": {
        "短传衔接": 1.2, "长传转移": 1.2, "直塞": 1.0, "传中": 1.4, "弧线球": 1.2, "外脚背": 1.0, "高压出球": 1.7,
        "第一脚触球": 1.4, "触球精度": 1.0, "控球能力": 1.0, "护球": 1.4, "逆足均衡度": 1.0,
        "出球视野/创造力": 1.0, "瞬间反应": 1.2, "空间感知与预判": 1.7, "比赛阅读能力": 1.7,
        "常规射门": 1.0, "不停球射门": 1.0, "挑射": 1.0, "远射": 1.0, "凌空触球": 1.0, "射门力量": 1.0, "点球": 1.0, "任意球": 1.0,
        "头球攻门": 1.0, "解围": 1.2,
        "盘带过人": 1.2, "推进突破": 1.7, "变向灵活性": 1.2, "跑位": 1.2, "无球进攻嗅觉": 1.0, "越位意识": 1.2,
        "一对一盯防": 1.4, "抢断": 1.2, "铲球": 1.2, "线路封堵": 1.2, "内收补位意识": 1.4, "防守选位": 1.4,
        "绝对速度": 1.2, "爆发速度": 1.2, "加速摆脱": 1.2, "回追防守": 1.4, "弹跳/制空": 1.2, "主动对抗": 1.2, "被动对抗": 1.2, "体能耐力": 1.4,
        "稳定性": 1.2, "大场面属性": 1.0, "赛场情绪": 1.0
    },
    "防守型中场 (DM)": {
        "短传衔接": 1.2, "长传转移": 1.2, "直塞": 1.0, "传中": 1.0, "弧线球": 1.0, "外脚背": 1.0, "高压出球": 1.7,
        "第一脚触球": 1.7, "触球精度": 1.0, "控球能力": 1.0, "护球": 1.7, "逆足均衡度": 1.0,
        "出球视野/创造力": 1.0, "瞬间反应": 1.2, "空间感知与预判": 1.7, "比赛阅读能力": 1.7,
        "常规射门": 1.0, "不停球射门": 1.0, "挑射": 1.0, "远射": 1.0, "凌空触球": 1.0, "射门力量": 1.0, "点球": 1.0, "任意球": 1.0,
        "头球攻门": 1.0, "解围": 1.4,
        "盘带过人": 1.0, "推进突破": 1.7, "变向灵活性": 1.0, "跑位": 1.0, "无球进攻嗅觉": 1.0, "越位意识": 1.2,
        "一对一盯防": 1.4, "抢断": 1.4, "铲球": 1.2, "线路封堵": 1.4, "内收补位意识": 1.4, "防守选位": 1.4,
        "绝对速度": 1.0, "爆发速度": 1.2, "加速摆脱": 1.0, "回追防守": 1.2, "弹跳/制空": 1.2, "主动对抗": 1.4, "被动对抗": 1.4, "体能耐力": 1.4,
        "稳定性": 1.2, "大场面属性": 1.0, "赛场情绪": 1.0
    },
    "组织型中场 (CM)": {
        "短传衔接": 1.7, "长传转移": 1.4, "直塞": 1.4, "传中": 1.0, "弧线球": 1.0, "外脚背": 1.0, "高压出球": 1.7,
        "第一脚触球": 1.7, "触球精度": 1.2, "控球能力": 1.4, "护球": 1.7, "逆足均衡度": 1.2,
        "出球视野/创造力": 1.7, "瞬间反应": 1.0, "空间感知与预判": 1.7, "比赛阅读能力": 1.7,
        "常规射门": 1.0, "不停球射门": 1.0, "挑射": 1.0, "远射": 1.2, "凌空触球": 1.0, "射门力量": 1.0, "点球": 1.0, "任意球": 1.0,
        "头球攻门": 1.0, "解围": 1.0,
        "盘带过人": 1.2, "推进突破": 1.4, "变向灵活性": 1.0, "跑位": 1.0, "无球进攻嗅觉": 1.0, "越位意识": 1.0,
        "一对一盯防": 1.2, "抢断": 1.2, "铲球": 1.0, "线路封堵": 1.2, "内收补位意识": 1.2, "防守选位": 1.2,
        "绝对速度": 1.0, "爆发速度": 1.0, "加速摆脱": 1.0, "回追防守": 1.2, "弹跳/制空": 1.0, "主动对抗": 1.2, "被动对抗": 1.2, "体能耐力": 1.4,
        "稳定性": 1.2, "大场面属性": 1.0, "赛场情绪": 1.0
    },
    "攻击型中场 (AM)": {
        "短传衔接": 1.4, "长传转移": 1.2, "直塞": 1.4, "传中": 1.0, "弧线球": 1.2, "外脚背": 1.2, "高压出球": 1.7,
        "第一脚触球": 1.7, "触球精度": 1.2, "控球能力": 1.2, "护球": 1.7, "逆足均衡度": 1.2,
        "出球视野/创造力": 1.4, "瞬间反应": 1.0, "空间感知与预判": 1.7, "比赛阅读能力": 1.7,
        "常规射门": 1.2, "不停球射门": 1.2, "挑射": 1.0, "远射": 1.2, "凌空触球": 1.0, "射门力量": 1.0, "点球": 1.0, "任意球": 1.2,
        "头球攻门": 1.0, "解围": 1.0,
        "盘带过人": 1.7, "推进突破": 1.7, "变向灵活性": 1.2, "跑位": 1.2, "无球进攻嗅觉": 1.2, "越位意识": 1.0,
        "一对一盯防": 1.0, "抢断": 1.0, "铲球": 1.0, "线路封堵": 1.0, "内收补位意识": 1.0, "防守选位": 1.0,
        "绝对速度": 1.0, "爆发速度": 1.2, "加速摆脱": 1.2, "回追防守": 1.0, "弹跳/制空": 1.0, "主动对抗": 1.0, "被动对抗": 1.2, "体能耐力": 1.2,
        "稳定性": 1.2, "大场面属性": 1.0, "赛场情绪": 1.0
    },
    "边锋 (W/M)": {
        "短传衔接": 1.2, "长传转移": 1.0, "直塞": 1.4, "传中": 1.2, "弧线球": 1.4, "外脚背": 1.0, "高压出球": 1.7,
        "第一脚触球": 1.7, "触球精度": 1.2, "控球能力": 1.2, "护球": 1.4, "逆足均衡度": 1.2,
        "出球视野/创造力": 1.4, "瞬间反应": 1.0, "空间感知与预判": 1.7, "比赛阅读能力": 1.7,
        "常规射门": 1.2, "不停球射门": 1.2, "挑射": 1.0, "远射": 1.0, "凌空触球": 1.0, "射门力量": 1.0, "点球": 1.0, "任意球": 1.0,
        "头球攻门": 1.0, "解围": 1.0,
        "盘带过人": 1.7, "推进突破": 1.7, "变向灵活性": 1.4, "跑位": 1.2, "无球进攻嗅觉": 1.2, "越位意识": 1.0,
        "一对一盯防": 1.0, "抢断": 1.0, "铲球": 1.0, "线路封堵": 1.0, "内收补位意识": 1.0, "防守选位": 1.0,
        "绝对速度": 1.2, "爆发速度": 1.4, "加速摆脱": 1.2, "回追防守": 1.2, "弹跳/制空": 1.0, "主动对抗": 1.0, "被动对抗": 1.2, "体能耐力": 1.2,
        "稳定性": 1.2, "大场面属性": 1.0, "赛场情绪": 1.0
    },
    "拖后前锋 (SS)": {
        "短传衔接": 1.7, "长传转移": 1.0, "直塞": 1.7, "传中": 1.0, "弧线球": 1.2, "外脚背": 1.0, "高压出球": 1.7,
        "第一脚触球": 1.7, "触球精度": 1.4, "控球能力": 1.4, "护球": 1.4, "逆足均衡度": 1.0,
        "出球视野/创造力": 1.4, "瞬间反应": 1.0, "空间感知与预判": 1.7, "比赛阅读能力": 1.7,
        "常规射门": 1.4, "不停球射门": 1.2, "挑射": 1.0, "远射": 1.0, "凌空触球": 1.0, "射门力量": 1.0, "点球": 1.0, "任意球": 1.0,
        "头球攻门": 1.0, "解围": 1.0,
        "盘带过人": 1.7, "推进突破": 1.7, "变向灵活性": 1.2, "跑位": 1.4, "无球进攻嗅觉": 1.4, "越位意识": 1.0,
        "一对一盯防": 1.0, "抢断": 1.0, "铲球": 1.0, "线路封堵": 1.0, "内收补位意识": 1.0, "防守选位": 1.0,
        "绝对速度": 1.0, "爆发速度": 1.2, "加速摆脱": 1.0, "回追防守": 1.0, "弹跳/制空": 1.0, "主动对抗": 1.0, "被动对抗": 1.2, "体能耐力": 1.0,
        "稳定性": 1.2, "大场面属性": 1.0, "赛场情绪": 1.0
    },
    "中锋 (CF)": {
        "短传衔接": 1.2, "长传转移": 1.0, "直塞": 1.0, "传中": 1.0, "弧线球": 1.2, "外脚背": 1.0, "高压出球": 1.4,
        "第一脚触球": 1.7, "触球精度": 1.2, "控球能力": 1.0, "护球": 1.7, "逆足均衡度": 1.2,
        "出球视野/创造力": 1.0, "瞬间反应": 1.2, "空间感知与预判": 1.7, "比赛阅读能力": 1.7,
        "常规射门": 1.7, "不停球射门": 1.4, "挑射": 1.2, "远射": 1.2, "凌空触球": 1.2, "射门力量": 1.2, "点球": 1.0, "任意球": 1.0,
        "头球攻门": 1.4, "解围": 1.0,
        "盘带过人": 1.2, "推进突破": 1.7, "变向灵活性": 1.0, "跑位": 1.4, "无球进攻嗅觉": 1.4, "越位意识": 1.2,
        "一对一盯防": 1.0, "抢断": 1.0, "铲球": 1.0, "线路封堵": 1.0, "内收补位意识": 1.0, "防守选位": 1.0,
        "绝对速度": 1.0, "爆发速度": 1.2, "加速摆脱": 1.0, "回追防守": 1.0, "弹跳/制空": 1.4, "主动对抗": 1.4, "被动对抗": 1.2, "体能耐力": 1.0,
        "稳定性": 1.2, "大场面属性": 1.0, "赛场情绪": 1.0
    }
}

ABILITY_DESC_MD = """
**一、传球类（1–7）**

1. **短传衔接**：无压迫或轻度压迫下的近距离短传、一脚出球精度与节奏。重点是连续配合、小范围传切的稳定度。
2. **长传转移**：中远距离横向、纵向长传的落点精度。用来转移进攻方向、找远端队友，含转移球与过顶球。
3. **直塞**：穿透防线的向前渗透传球。评估传球时机、线路选择、力度控制，能否给到队友单刀、半单刀。
4. **传中**：边路向禁区输送球。含低平球、高球、倒三角，衡量落点是否适配包抄队友。
5. **弧线球**：用弧线控制皮球轨迹，既用于传球绕开防守人，也用于弧线射门，甚至是过人。评估弧线控制、轨迹与落点精度。挑传包括在此。
6. **外脚背**：用外脚背处理球，含外脚背传球与射门。评估动作熟练度、出球精度、力度控制。
7. **高压出球**：在对手贴身逼抢、狭小受限空间内的出球容错。重点看压迫下失误次数、能否合理把球摘出去。

**二、触球与持球类（8–12）**

8. **第一脚触球**：来球第一下的卸球、停球质量。能否把球停进可控范围，为后续传、射、带创造衔接条件。
9. **触球精度**：单次触球的质量，含拨、推、扣、卸球的轻重控制，以及不规则来球（反弹球、旋转球、半高球）的处理自然度。
10. **控球能力**：原地、低速以及高速状态下连续持球的稳定性，长时间把球留在脚下不丢失，甚至是有对抗、冲刺环境下维持触球连续性。
11. **护球**：用身体隔开防守人，在贴身对抗、上抢干扰下守住球权。含背身持球场景。侧重身位卡位、对抗生存。
12. **逆足均衡度**：非惯用脚在传球、停球、射门、持球时的综合能力。逆足越强，左右脚选择越丰富。

**三、球商、视野、反应类（13–16）**

13. **出球视野/创造力**：发现隐蔽空档、想出非常规传球线路的能力。侧重 “能不能找到别人看不到的机会”，是传球思路层面。
14. **瞬间反应**：球发生变向、反弹、意外偏转时的神经反应速度，属生理反应层面，与球商无关。
15. **空间感知与预判**：预判球落点、对手跑动路线、即将出现的空当，提前占位、提前启动的能力，含把球传到空当里的意识。偏局部、动态。
16. **比赛阅读能力**：读懂场上局势、攻防节奏、对方阵型漏洞、战术意图与整体走向。偏全局、结构。

**四、射门与终结类（17–24）**

17. **常规射门**：接球调整后的常规射门。评估射正率、常规机会终结效率。
18. **不停球射门**：不做停球调整直接迎球射门，考研时机、发力、瞄准的同步性。
19. **挑射**：把球挑过出击门将的挑射，评估力度与高度控制。
20. **远射**：禁区外远距离射门，含发力、瞄准、绕开封堵的能力。
21. **凌空触球**：空中来球直接用身体部位处理，含凌空射门、凌空传球、凌空垫做、凌空卸球调整。评估时机、身体姿态、击球部位与力度。
22. **射门力量**：射门输出的球速，决定门将扑救难度。是纯物理属性，与瞄准精度分开评。
23. **点球**：点球点射门的稳定性、压力下的命中能力。
24. **任意球**：定位球直接射门，含弧线、下坠、绕墙、攻门框范围的综合能力。

**五、争顶与解围（25–26）**

25. **头球攻门**：进攻端头球抢点攻门，判断落点、控制方向与力度。
26. **解围**：危险区域把球清除到安全区域（含头顶、脚尖捅出、大脚清球）。不追求找队友，优先化解危机。

**六、进攻盘带、推进、无球（27–32）**

27. **盘带过人**：一对一面对防守人，靠技术动作完成摆脱、过人。单次动作的成败。
28. **推进突破**：持球纵向向前推进，持续带球冲击防线，含带球、选线、持续摆脱。是较长距离连续推进能力。可以是连续过人或加速冲击后传射，重点是击溃防线。
29. **变向灵活性**：狭小空间急停、扣球、转身、变向的灵巧度，侧重改变行进方向的敏捷。
30. **跑位**：无球时主动跑动拉扯防线、寻找接球空间的跑动选择。
31. **无球进攻嗅觉**：在进攻区域捕捉射门、补射、抢点机会的本能，对危险落点的敏感度。
32. **越位意识**：进攻端解读越位陷阱、适时启动；防守端统一防线、把控时机制造越位。双向属性，进攻球员只评反越位，防守球员只评造越位。

**七、防守技术与意识（33–38）**

33. **一对一盯防**：贴身跟防对手持球或无球人，限制接球、转身、带球。
34. **抢断**：合理时机上前争夺球权，从对手脚下把球抢下来（站立状态）。
35. **铲球**：倒地铲断的时机、控制、干净程度，兼顾断球与少吃牌。
36. **线路封堵**：预判皮球飞行路线并主动阻挡，含截传球线路、封射门线路。考时机、站位、成功率。
37. **内收补位意识**：队友离开防守位置时主动向内收拢、填补空当。
38. **防守选位**：防守时站位选择，平衡盯人、保护空间、兼顾内部空档。

**八、速度、爆发、身体（39–46）**

39. **绝对速度**：无球冲刺能达到的最高奔跑速度。
40. **爆发速度**：静止或低速瞬间启动加速，无球起步爆发力。
41. **加速摆脱**：带球状态下加速，靠启动拉开与防守人的距离。与 40 的差别在于 “带球加速”。
42. **回追防守**：落后于对手时向后、侧向冲刺追赶与干扰。不只看速度，兼顾追防选位与干扰质量。
43. **弹跳/制空**：起跳高度、空中停留时间，争夺空中球的身体基础。
44. **主动对抗**：主动发力卡位、顶靠、争抢身位，主动争夺空间。
45. **被动对抗**：被撞击、挤压时稳住重心不失去身位、不被挤开的扛冲击能力。
46. **体能耐力**：长时间高强度跑动、反复冲刺，保持动作质量直到比赛后段。

**九、特质兑现组（47–49）**

47. **稳定性**：衡量所有赛事表现及出场的稳定性，包括各类比赛能否稳定表现以及影响稳定出场的轮休需要、耐伤程度、受伤概率与恢复速度。
48. **大场面属性**：淘汰赛、决赛等高压关键场次保持动作质量、稳定发挥的倾向；低分代表高压下失常。
49. **赛场情绪**：情绪管理能力，减少冲动犯规、头脑发热、动作变形；也包含对队友的鼓舞、对对手的震慑。
"""

DEFAULT_REFERENCE_PLAYERS = {
    "短传衔接": "哈维", "长传转移": "皮尔洛", "直塞": "梅西", "传中": "贝克汉姆",
    "弧线球": "小儒尼尼奥", "外脚背": "夸雷斯马", "高压出球": "伊涅斯塔",
    "第一脚触球": "梅西", "触球精度": "梅西", "控球能力": "马拉多纳", "护球": "德罗巴", "逆足均衡度": "卡索拉",
    "出球视野/创造力": "梅西", "瞬间反应": "盖德穆勒", "空间感知与预判": "梅西", "比赛阅读能力": "贝肯鲍尔",
    "常规射门": "盖德·穆勒", "不停球射门": "罗马里奥", "挑射": "梅西", "远射": "杰拉德",
    "凌空触球": "范巴斯滕", "射门力量": "罗伯托·卡洛斯", "点球": "C罗", "任意球": "小儒尼尼奥",
    "头球攻门": "比埃尔霍夫", "解围": "特里",
    "盘带过人": "马拉多纳", "推进突破": "罗纳尔多", "变向灵活性": "梅西", "跑位": "托马斯·穆勒",
    "无球进攻嗅觉": "因扎吉", "越位意识": "因扎吉/巴雷西",
    "一对一盯防": "马尔蒂尼", "抢断": "坎特", "铲球": "卡纳瓦罗", "线路封堵": "卡塞米罗",
    "内收补位意识": "拉姆", "防守选位": "内斯塔",
    "绝对速度": "贝尔", "爆发速度": "罗纳尔多", "加速摆脱": "亨利", "回追防守": "凯尔·沃克",
    "弹跳/制空": "C罗", "主动对抗": "维埃里", "被动对抗": "马拉多纳", "体能耐力": "内德维德",
    "稳定性": "萨内蒂", "大场面属性": "齐达内", "赛场情绪": "马尔蒂尼"
}

# 初始化状态
if 'ability_text' not in st.session_state:
    st.session_state.ability_text = "\n".join(DEFAULT_ABILITIES)
if "has_generated" not in st.session_state:
    st.session_state.has_generated = False
if "player_name_input" not in st.session_state:
    st.session_state.player_name_input = ""
if "edge_color_pick" not in st.session_state:
    st.session_state.edge_color_pick = "#d4af37"
if "fill_color_pick" not in st.session_state:
    st.session_state.fill_color_pick = "#e02020"
if "history_data" not in st.session_state:
    st.session_state.history_data = []
if "weight_editor_version" not in st.session_state:
    st.session_state.weight_editor_version = 0
if "selected_pos_name" not in st.session_state:
    st.session_state.selected_pos_name = None
if "view_record_id" not in st.session_state:
    st.session_state.view_record_id = None
if "view_record" not in st.session_state:
    st.session_state.view_record = None
if "delete_confirm_id" not in st.session_state:
    st.session_state.delete_confirm_id = None
if "clear_all_confirm" not in st.session_state:
    st.session_state.clear_all_confirm = False
if "view_mode" not in st.session_state:
    st.session_state.view_mode = "评分模式"
if "current_data" not in st.session_state:
    st.session_state.current_data = None

# ==========================================
# 5. 数据库交互函数
# ==========================================
def load_history_from_db():
    try:
        response = supabase.table("players").select("*").execute()
        history = []
        for row in response.data:
            record = row["data"]
            record["id"] = row["id"]
            record["timestamp"] = row["created_at"]
            ensure_card_profile(record)
            history.append(record)
        return history
    except Exception as e:
        st.error(f"读取历史记录失败：{e}")
        return []

def save_history_to_db(player_data):
    try:
        ensure_card_profile(player_data)
        supabase.table("players").delete().eq("player_name", player_data["player_name"]).execute()
        supabase.table("players").insert({
            "player_name": player_data["player_name"],
            "data": player_data
        }).execute()
        return True
    except Exception as e:
        st.error(f"保存失败：{e}")
        return False

def delete_history_from_db(record_id):
    try:
        supabase.table("players").delete().eq("id", record_id).execute()
        return True
    except Exception as e:
        st.error(f"删除失败：{e}")
        return False

def clear_all_history_from_db():
    try:
        supabase.table("players").delete().neq("id", "00000000-0000-0000-0000-000000000000").execute()
        return True
    except Exception as e:
        st.error(f"清空失败：{e}")
        return False

if "db_loaded" not in st.session_state:
    st.session_state.history_data = load_history_from_db()
    st.session_state.db_loaded = True

# ==========================================
# 6. 绘图与渲染
# ==========================================
def player_radar_plotly(
    player_name, abilities, rank_list, score_list,
    weighted_score_sum, weighted_max_sum, weighted_avg_score,
    fill_color="#e02020", edge_color="#d4af37",
    compact=False
):
    n = len(abilities)
    angles = np.linspace(0, 360, n, endpoint=False).tolist()
    r_values = score_list + [score_list[0]]
    theta_values = angles + [angles[0]]

    tick_texts = []
    for ab, rk in zip(abilities, rank_list):
        color = RANK_COLOR_MAP.get(rk, "#333333")
        text = f"{ab}<br><span style='color:{color}; font-weight:bold;'>({rk})</span>"
        tick_texts.append(text)

    hover_texts = [
        f"<b>{ab}</b><br>分值: {sc:.1f}<br>评级: {rk}"
        for ab, sc, rk in zip(abilities, score_list, rank_list)
    ]
    hover_texts.append(hover_texts[0])

    fill_rgba = hex_to_rgba(fill_color, alpha=0.78)
    fig = go.Figure()

    theta_circle = np.linspace(0, 360, 360).tolist()
    bg_colors = ["#f5f5f5", "#ffffff", "#f5f5f5", "#ffffff", "#f5f5f5"]
    bg_radii = [10, 8, 6, 4, 2]

    for radius, color in zip(bg_radii, bg_colors):
        fig.add_trace(go.Scatterpolar(
            r=[radius] * 360, theta=theta_circle, fill='toself', fillcolor=color,
            mode='lines', line=dict(width=0, color=color), hoverinfo='none', showlegend=False
        ))

    fig.add_trace(go.Scatterpolar(
        r=r_values, theta=theta_values, fill='toself', fillcolor=fill_rgba,
        line=dict(color=edge_color, width=3.6 if compact else 2.5),
        text=hover_texts, hovertemplate="%{text}<extra></extra>", name=player_name
    ))

    radial_r, radial_theta = [], []
    for a in angles:
        radial_r += [0, 10, None]
        radial_theta += [a, a, None]
    fig.add_trace(go.Scatterpolar(
        r=radial_r, theta=radial_theta, mode='lines',
        line=dict(color='rgba(255, 255, 255, 0.5)', width=0.8),
        hoverinfo='none', showlegend=False
    ))

    ring_r, ring_theta = [], []
    for r_circle in [2, 4, 6, 8]:
        ring_r += [r_circle] * 360 + [None]
        ring_theta += theta_circle + [None]
    fig.add_trace(go.Scatterpolar(
        r=ring_r, theta=ring_theta, mode='lines',
        line=dict(color='rgba(255, 255, 255, 0.5)', width=0.8),
        hoverinfo='none', showlegend=False
    ))

    fig.add_trace(go.Scatterpolar(
        r=[10] * 360, theta=theta_circle, mode='lines',
        line=dict(color='rgba(255, 255, 255, 0.85)', width=1.3),
        hoverinfo='none', showlegend=False
    ))

    if compact:
        dynamic_font_size = 14
        margin = dict(l=30, r=30, t=8, b=8)
        height = 1040
        polar_domain = dict(x=[0.03, 0.97], y=[0.03, 0.97])
        radial_range = [0, 11.25]
        title_text = ""
    else:
        dynamic_font_size = 13
        margin = dict(l=220, r=220, t=100, b=100)
        height = 1100
        polar_domain = dict(x=[0.0, 1.0], y=[0.0, 1.0])
        radial_range = [0, 11.5]
        title_text = (
            f"<b>{player_name}</b><br>"
            f"总分: {weighted_score_sum:.1f}<br>"
            f"综合评级: {total_score_to_rank(weighted_score_sum)}"
        )

    fig.update_layout(
        polar=dict(
            domain=polar_domain,
            radialaxis=dict(visible=False, range=radial_range),
            angularaxis=dict(
                tickmode='array', tickvals=angles, ticktext=tick_texts,
                tickfont=dict(size=dynamic_font_size, family="SimHei"),
                gridcolor="rgba(0,0,0,0)",
                linecolor="rgba(0,0,0,0)",
                ticks="",
                ticklen=0,
                rotation=90,
                direction="clockwise"
            ),
            bgcolor="white"
        ),
        title=dict(
            text=title_text,
            font=dict(size=16, family="SimHei", color="#333333"),
            x=0.02, y=0.98, xanchor="left", yanchor="top"
        ),
        showlegend=False,
        margin=margin,
        height=height,
        paper_bgcolor="white"
    )
    return fig


@st.cache_data(show_spinner=False, max_entries=8)
def _cached_radar_json(
    player_name, abilities_tuple, rank_tuple, score_tuple,
    weighted_score_sum, weighted_max_sum, weighted_avg_score,
    fill_color, edge_color, compact=False, _cache_version="v9"
):
    fig = player_radar_plotly(
        player_name,
        list(abilities_tuple),
        list(rank_tuple),
        list(score_tuple),
        weighted_score_sum,
        weighted_max_sum,
        weighted_avg_score,
        fill_color,
        edge_color,
        compact=compact
    )
    return fig.to_plotly_json()


def render_radar_only(data, compact=False):
    fig_json = _cached_radar_json(
        data["player_name"],
        tuple(data["abilities"]),
        tuple(data["rank_list"]),
        tuple(data["score_list"]),
        float(data["weighted_score_sum"]),
        float(data["weighted_max_sum"]),
        float(data["weighted_avg_score"]),
        str(data.get("fill_color", "#e02020")),
        str(data.get("edge_color", "#d4af37")),
        compact=compact,
        _cache_version="v9"
    )
    chart_config = {
        'displayModeBar': True,
        'modeBarButtonsToRemove': [
            'zoom2d', 'pan2d', 'select2d', 'lasso2d',
            'zoomIn2d', 'zoomOut2d', 'autoScale2d', 'resetScale2d'
        ],
        'displaylogo': False
    }
    st.plotly_chart(fig_json, use_container_width=True, config=chart_config)


def render_result(data):
    render_radar_only(data, compact=False)
    st.markdown(compact_html(f"""
    <div style='text-align: center; font-size: 18px; margin-top: -20px; margin-bottom: 20px;'>
        <span style='color: #666;'>总分：</span><b>{data['weighted_score_sum']:.1f}</b> <span style='color: #999;'>/ {data['weighted_max_sum']:.1f}</span>
        &nbsp;&nbsp;&nbsp;|&nbsp;&nbsp;&nbsp;
        <span style='color: #666;'>加权平均分：</span><b>{data['weighted_avg_score']:.2f}</b> <span style='color: #999;'>/ 11.0</span>
        &nbsp;&nbsp;&nbsp;|&nbsp;&nbsp;&nbsp;
        <span style='color: #666;'>综合评级：</span><b style='font-size: 20px;'>{total_score_to_rank(data['weighted_score_sum'])}</b>
    </div>
    """), unsafe_allow_html=True)

    df_to_show = data['df_display']
    if isinstance(df_to_show, list):
        df_to_show = pd.DataFrame(df_to_show)
    st.dataframe(df_to_show, width="stretch", hide_index=True)
    return df_to_show


# ==========================================
# 6.5 展示模式组件（固定照片/故事尺寸 + 队徽轮廓发光）
# ==========================================
def render_player_card_html(data, cp):
    player_name = html.escape(data.get("player_name", "未命名球员"))
    eng_name_raw = cp.get("english_name", "").strip() or data.get("player_name", "")
    eng_name = html.escape(eng_name_raw)
    subtitle_raw = cp.get("subtitle", "").strip()
    subtitle = html.escape(subtitle_raw)
    season = html.escape(str(cp.get("season", "")).strip())
    card_num = html.escape(str(cp.get("card_number", "")).strip())
    pos_text = html.escape(str(cp.get("position_text", "")).strip())
    pa_text = html.escape(str(cp.get("pa_text", "PA")).strip() or "PA")
    photo_url = html.escape(str(cp.get("photo_url", "")).strip(), quote=True)
    club_badge = html.escape(str(cp.get("club_badge_url", "")).strip(), quote=True)
    nation_badge = html.escape(str(cp.get("nation_badge_url", "")).strip(), quote=True)
    story_raw = str(cp.get("story", "")).strip()
    story_html = html.escape(story_raw).replace("\n", "<br>")

    border_color = str(cp.get("card_border_color", "") or "#d4af37").strip()
    border_rgba = hex_to_rgba(border_color, 0.42)
    card_bg_url = html.escape(str(cp.get("card_bg_url", "")).strip(), quote=True)

    score_sum = data.get("weighted_score_sum", 0)
    overall_rank = total_score_to_rank(score_sum)

    if card_bg_url:
        card_bg_css = f"background: url('{card_bg_url}') center / 100% 100% no-repeat;"
    else:
        card_bg_css = "background: linear-gradient(165deg, #2b0505 0%, #520c0c 42%, #1a0303 100%);"

    season_html = (
        f"<div style='color:#ffd86b; font-size:20px; font-weight:900; letter-spacing:0.5px; margin-top:4px; text-shadow:0 2px 6px #000;'>{season}</div>"
        if season else ""
    )
    number_html = (
        f"<div style='font-size:54px; font-weight:900; color:#ffd86b; text-shadow:0 3px 10px #000; line-height:1;'>{card_num}</div>"
        if card_num else ""
    )
    subtitle_html = (
        f"<div style='color:#ffb347; font-size:18px; margin-top:6px; font-weight:800; letter-spacing:1px; text-shadow:0 2px 6px #000;'>{subtitle}</div>"
        if subtitle else ""
    )
    pos_html = (
        f"<span style='color:#fff; font-weight:900; font-size:20px; letter-spacing:0.5px; text-shadow:0 1px 4px #000;'>{pos_text}</span>"
        if pos_text else ""
    )

    # 固定高度 480px 的照片区
    if photo_url:
        photo_html = f"""
        <div style="flex:0 0 480px; height:480px; overflow:hidden; border-bottom:2px solid {border_color}; background:rgba(0,0,0,0.25);">
            <img src="{photo_url}" style="width:100%; height:100%; object-fit:cover; object-position:center 15%; display:block;" />
        </div>
        """
    else:
        photo_html = f"""
        <div style="flex:0 0 480px; height:480px; background:radial-gradient(circle at 50% 35%, rgba(90,16,16,0.85) 0%, rgba(34,8,8,0.9) 65%, rgba(15,4,4,0.95) 100%); display:flex; align-items:center; justify-content:center; border-bottom:2px solid {border_color}; color:rgba(255,215,120,0.34); font-size:42px; font-weight:900; letter-spacing:6px;">
            经典照片位
        </div>
        """

    # 队徽：已上传图片时用 drop-shadow 沿透明 PNG 轮廓描边（去掉矩形边框盒）；未上传保持虚线预留槽
    badge_glow_style = f"filter: drop-shadow(0 0 2px {border_color}) drop-shadow(0 0 6px {border_rgba});"
    nation_slot_html = (
        f"<img src='{nation_badge}' style='max-height:80px; max-width:116px; width:auto; height:auto; object-fit:contain; display:block; {badge_glow_style}' />"
        if nation_badge else
        "<div style='height:80px; width:116px; border:2px dashed rgba(127,200,255,0.55); border-radius:8px; background:rgba(127,200,255,0.07);'></div>"
    )
    club_slot_html = (
        f"<img src='{club_badge}' style='max-height:96px; max-width:96px; width:auto; height:auto; object-fit:contain; display:block; {badge_glow_style}' />"
        if club_badge else
        f"<div style='height:96px; width:96px; border:2px dashed {border_color}; border-radius:14px; background:rgba(0,0,0,0.15);'></div>"
    )

    card_html = f"""
    <div style="width:100%; height:1160px; box-sizing:border-box; display:flex; flex-direction:column; {card_bg_css} border:3px solid {border_color}; border-radius:20px; box-shadow:0 0 30px {border_rgba}, inset 0 0 24px rgba(0,0,0,0.65); overflow:hidden; color:#fff; font-family:'SimHei', sans-serif;">
        <div style="flex:0 0 auto; display:flex; justify-content:space-between; align-items:flex-start; padding:14px 22px 10px 22px; background:linear-gradient(90deg, rgba(0,0,0,0.32), rgba(0,0,0,0.16)); border-bottom:1.5px solid {border_color};">
            <div style="display:flex; flex-direction:column; align-items:flex-start;">
                <span style="background:#b31212; color:#ffd86b; border:2px solid {border_color}; padding:5px 18px; border-radius:9px; font-size:20px; font-weight:900; letter-spacing:1.5px;">{overall_rank}</span>
                {season_html}
            </div>
            {number_html}
        </div>

        {photo_html}

        <div style="flex:0 0 auto; padding:14px 20px 10px 20px; text-align:center; background:linear-gradient(180deg, rgba(0,0,0,0.38), rgba(0,0,0,0.16));">
            <div style="color:#ffd86b; font-size:28px; font-weight:900; letter-spacing:1.5px; line-height:1.2; text-shadow:0 2px 8px rgba(0,0,0,0.85);">{eng_name}</div>
            <div style="color:#ffe8b0; font-size:22px; font-weight:900; margin-top:4px; line-height:1.25; letter-spacing:1px; text-shadow:0 2px 6px rgba(0,0,0,0.85);">{player_name}</div>
            {subtitle_html}
        </div>

        <div style="flex:0 0 auto; display:flex; align-items:center; justify-content:space-between; gap:12px; padding:12px 22px; background:rgba(0,0,0,0.36); border-top:2px solid {border_color}; border-bottom:2px solid {border_color};">
            <div style="flex:0 0 auto;">
                {nation_slot_html}
            </div>
            <div style="flex:1 1 auto; display:flex; align-items:center; justify-content:center; gap:16px;">
                <span style="color:#ffd86b; font-weight:900; font-size:20px; letter-spacing:1px; text-shadow:0 1px 4px #000;">{pa_text}</span>
                {pos_html}
            </div>
            <div style="flex:0 0 auto;">
                {club_slot_html}
            </div>
        </div>

        <div style="flex:0 0 300px; height:300px; padding:14px 20px 10px 20px; display:flex; flex-direction:column; box-sizing:border-box;">
            <div style="height:276px; flex:0 0 276px; overflow-y:auto; background:rgba(0,0,0,0.42); border-left:4px solid {border_color}; border-radius:10px; padding:16px 18px; font-size:16.5px; line-height:1.85; color:#f7ebd8; box-sizing:border-box;">
                {story_html if story_html else '<span style="color:rgba(255,215,120,0.5);">暂无故事内容，可在下方编辑区添加。</span>'}
            </div>
        </div>

        <div style="flex:0 0 auto; padding:8px 20px 14px 20px; text-align:center; background:rgba(0,0,0,0.32); border-top:1px solid {border_color};">
            <div style="color:rgba(255,216,107,0.78); font-size:13px; letter-spacing:4px; font-weight:700;">FOOTBALL PLAYER</div>
        </div>
    </div>
    """
    st.markdown(compact_html(card_html), unsafe_allow_html=True)


def render_tags_and_brief_box(data, cp, overall_rank):
    border_color = str(cp.get("card_border_color", "") or "#d4af37").strip()
    tags = cp.get("tags", [])
    pills = []
    if isinstance(tags, list):
        for t in tags:
            if not isinstance(t, dict):
                continue
            txt = html.escape(str(t.get("text", "")).strip())
            if not txt:
                continue
            rk = str(t.get("rank", "A"))
            color = RANK_COLOR_MAP.get(rk, "#ff8529")
            pill_html = f"""
            <div style="display:inline-flex; align-items:center; margin:6px 12px 6px 0; padding:10px 22px; border-radius:999px; background:linear-gradient(135deg, rgba(22,22,22,0.95), rgba(48,48,48,0.92)); border:2.5px solid {color}; box-shadow:0 0 16px {hex_to_rgba(color, 0.6)}; color:#fff; font-size:17px; font-weight:900; letter-spacing:0.8px;">
                {txt}
            </div>
            """
            pills.append(compact_html(pill_html))

    tags_row_html = (
        f"<div style='display:flex; flex-wrap:wrap; align-items:center; margin:8px 0 10px 0;'>{''.join(pills)}</div>"
        if pills else ""
    )

    brief_raw = str(cp.get("brief_intro", "")).strip()
    brief_html = html.escape(brief_raw).replace("\n", "<br>")
    score_sum = float(data.get("weighted_score_sum", 0))
    avg_score = float(data.get("weighted_avg_score", 0))
    player_name = html.escape(data.get("player_name", "未命名球员"))
    pos_text = html.escape(str(cp.get("position_text", "")).strip())
    pos_span = f" · {pos_text}" if pos_text else ""

    block = f"""
    <div style="width:100%; background:linear-gradient(135deg, rgba(38,6,6,0.96), rgba(72,12,12,0.92)); border:2px solid {border_color}; border-radius:18px; padding:20px 24px; color:#f3e7d3; font-family:'SimHei', sans-serif; box-shadow:0 0 20px rgba(0,0,0,0.32); margin-bottom:14px;">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
            <span style="font-size:22px; font-weight:900; color:#ffd86b;">{player_name}{pos_span} <span style="font-size:17px; color:#ffb347;">· {overall_rank}</span></span>
            <span style="font-size:16px; color:#ffd86b; font-weight:800;">总分 {score_sum:.1f} | 加权均分 {avg_score:.2f} / 11.0</span>
        </div>
        {tags_row_html}
        <div style="font-size:16.5px; line-height:1.7; color:#f7ebd8; background:rgba(0,0,0,0.26); border-left:4px solid {border_color}; border-radius:8px; padding:12px 16px;">
            {brief_html if brief_html else '暂无简要介绍，可在下方编辑区添加。'}
        </div>
    </div>
    """
    st.markdown(compact_html(block), unsafe_allow_html=True)


def render_display_mode(data):
    cp = ensure_card_profile(data)
    overall_rank = total_score_to_rank(data.get("weighted_score_sum", 0))

    st.markdown("""
    <style>
    .block-container {
        padding-top: 0.8rem !important;
        padding-bottom: 0.8rem !important;
        padding-left: 1rem !important;
        padding-right: 1rem !important;
        max-width: 100% !important;
    }
    div[data-testid="stHorizontalBlock"] {
        align-items: stretch !important;
    }
    </style>
    """, unsafe_allow_html=True)

    with st.container(border=True):
        left_col, right_col = st.columns([1.02, 1.88], gap="large")

        with left_col:
            render_player_card_html(data, cp)

        with right_col:
            render_tags_and_brief_box(data, cp, overall_rank)
            render_radar_only(data, compact=True)


def render_card_editor(data, cp):
    uid = str(data.get("id") or data.get("player_name", "player"))
    st.markdown("---")
    with st.expander("✏️ 编辑展示卡面（年份/号码/标签/照片/队徽/自制卡面背景/边框颜色/简介/故事）", expanded=False):
        st.caption("卡面照片区固定 480px 高、故事区固定 276px 高（超出滚动）。队徽轮廓描边依赖透明背景 PNG，通过 drop-shadow 沿透明轮廓发光；不透明矩形图仍会按矩形显示。")
        c1, c2, c3 = st.columns(3)
        with c1:
            cp["season"] = st.text_input("赛季 / 年份（手动设置）", value=cp.get("season", ""), placeholder="例如：2014-15", key=f"cp_season_{uid}")
            cp["card_number"] = st.text_input("卡面号码（手动设置）", value=str(cp.get("card_number", "")), placeholder="例如：10", key=f"cp_num_{uid}")
            cp["english_name"] = st.text_input("英文名 / 外文名", value=cp.get("english_name", ""), key=f"cp_eng_{uid}")
        with c2:
            cp["subtitle"] = st.text_input("副标题 / 称号", value=cp.get("subtitle", ""), key=f"cp_sub_{uid}")
            cp["position_text"] = st.text_input("位置 / 角色", value=cp.get("position_text", ""), placeholder="例如：RW / F9", key=f"cp_pos_{uid}")
            cp["pa_text"] = st.text_input("PA标识", value=cp.get("pa_text", "PA"), key=f"cp_pa_{uid}")
        with c3:
            cp["club_name"] = st.text_input("俱乐部名称", value=cp.get("club_name", ""), key=f"cp_club_{uid}")
            cp["nation_name"] = st.text_input("国家队名称", value=cp.get("nation_name", ""), key=f"cp_nat_{uid}")
            cp["card_border_color"] = st.color_picker(
                "卡面外线 / 边框颜色",
                value=cp.get("card_border_color", "#d4af37") or "#d4af37",
                key=f"cp_border_color_{uid}"
            )

        st.markdown("##### 1) 标签管理（分类仅用于整理，展示时只显示标签文本；同类可添加多个）")
        tags_list = cp.get("tags", [])
        if not isinstance(tags_list, list) or len(tags_list) == 0:
            tags_df = pd.DataFrame(columns=["category", "text", "rank"])
        else:
            tags_df = pd.DataFrame(tags_list)
            for col_name in ["category", "text", "rank"]:
                if col_name not in tags_df.columns:
                    tags_df[col_name] = ""
        edited_tags = st.data_editor(
            tags_df[["category", "text", "rank"]],
            num_rows="dynamic",
            use_container_width=True,
            hide_index=True,
            key=f"tags_editor_{uid}",
            column_config={
                "category": st.column_config.SelectboxColumn("分类(仅整理用)", options=TAG_CATEGORIES, required=True),
                "text": st.column_config.TextColumn("标签展示内容"),
                "rank": st.column_config.SelectboxColumn("颜色评级", options=RANK_OPTIONS, required=True),
            }
        )
        clean_tags = []
        for row in edited_tags.to_dict(orient="records"):
            txt = str(row.get("text", "") or "").strip()
            if not txt:
                continue
            cat = str(row.get("category", "特点") or "特点")
            if cat not in TAG_CATEGORIES:
                cat = "特点"
            rk = str(row.get("rank", "A") or "A")
            if rk not in RANK_OPTIONS:
                rk = "A"
            clean_tags.append({"category": cat, "text": txt, "rank": rk})
        cp["tags"] = clean_tags

        st.markdown("##### 2) 简要介绍与故事")
        cp["brief_intro"] = st.text_area("简要介绍（放雷达图上方背景区）", value=cp.get("brief_intro", ""), height=80, key=f"cp_brief_{uid}")
        cp["story"] = st.text_area("球员介绍及故事（放卡面固定故事区内，超出滚动）", value=cp.get("story", ""), height=130, key=f"cp_story_{uid}")

        st.markdown("##### 3) 照片、队徽与自制卡面背景（支持 URL 或本地上传）")
        st.caption("队徽建议上传透明背景 PNG，这样 drop-shadow 才会沿着队徽轮廓描边。若同时填写 URL 和上传文件，优先使用上传的文件。")
        u1, u2, u3, u4 = st.columns(4)
        with u1:
            photo_url_in = st.text_input(
                "经典照片 URL",
                value=cp.get("photo_url", "") if not str(cp.get("photo_url", "")).startswith("data:") else "",
                key=f"cp_photo_url_{uid}"
            )
            photo_file = st.file_uploader("或上传经典照片（建议竖版）", type=["png", "jpg", "jpeg", "webp"], key=f"cp_photo_file_{uid}")
            if photo_file is not None:
                cp["photo_url"] = file_to_data_uri(photo_file)
            elif photo_url_in.strip():
                cp["photo_url"] = photo_url_in.strip()
        with u2:
            club_url_in = st.text_input(
                "俱乐部队徽 URL（建议透明PNG）",
                value=cp.get("club_badge_url", "") if not str(cp.get("club_badge_url", "")).startswith("data:") else "",
                key=f"cp_club_url_{uid}"
            )
            club_file = st.file_uploader("或上传俱乐部队徽（透明PNG最佳）", type=["png", "jpg", "jpeg", "webp"], key=f"cp_club_file_{uid}")
            if club_file is not None:
                cp["club_badge_url"] = file_to_data_uri(club_file)
            elif club_url_in.strip():
                cp["club_badge_url"] = club_url_in.strip()
        with u3:
            nation_url_in = st.text_input(
                "国家队队徽 / 国旗 URL",
                value=cp.get("nation_badge_url", "") if not str(cp.get("nation_badge_url", "")).startswith("data:") else "",
                key=f"cp_nation_url_{uid}"
            )
            nation_file = st.file_uploader("或上传国家队队徽（透明PNG最佳）", type=["png", "jpg", "jpeg", "webp"], key=f"cp_nation_file_{uid}")
            if nation_file is not None:
                cp["nation_badge_url"] = file_to_data_uri(nation_file)
            elif nation_url_in.strip():
                cp["nation_badge_url"] = nation_url_in.strip()
        with u4:
            bg_url_in = st.text_input(
                "自制卡面背景 URL",
                value=cp.get("card_bg_url", "") if not str(cp.get("card_bg_url", "")).startswith("data:") else "",
                key=f"cp_bg_url_{uid}"
            )
            bg_file = st.file_uploader("或上传自制卡面背景图", type=["png", "jpg", "jpeg", "webp"], key=f"cp_bg_file_{uid}")
            if bg_file is not None:
                cp["card_bg_url"] = file_to_data_uri(bg_file)
            elif bg_url_in.strip():
                cp["card_bg_url"] = bg_url_in.strip()
            if cp.get("card_bg_url", "") and st.button("清除已上传卡面背景", use_container_width=True, key=f"clear_bg_{uid}"):
                cp["card_bg_url"] = ""
                st.rerun()

        if st.button("✅ 应用并更新展示卡面", type="primary", use_container_width=True):
            data["card_profile"] = cp
            if st.session_state.get("view_record") is not None:
                st.session_state.view_record["card_profile"] = cp
            if st.session_state.get("current_data") is not None:
                st.session_state.current_data["card_profile"] = cp
            st.success("展示卡面信息已更新！如需永久保存，请点击下方保存到云端。")
            st.rerun()


# ==========================================
# 7. 网页 UI 界面与交互
# ==========================================
st.set_page_config(page_title="足球球员评分看板", layout="wide")
st.title("⚽ 足球球员评分看板")

mode_col1, mode_col2, _ = st.columns([1.4, 1.4, 5])
with mode_col1:
    if st.button(
        "📋 评分模式",
        type="primary" if st.session_state.view_mode == "评分模式" else "secondary",
        use_container_width=True
    ):
        st.session_state.view_mode = "评分模式"
        st.rerun()
with mode_col2:
    if st.button(
        "🖼️ 展示模式",
        type="primary" if st.session_state.view_mode == "展示模式" else "secondary",
        use_container_width=True
    ):
        st.session_state.view_mode = "展示模式"
        st.rerun()

# ==========================================
# 8. 侧边栏（仅评分模式渲染）
# ==========================================
current_abilities = [
    line.strip()
    for line in st.session_state.get('ability_text', "\n".join(DEFAULT_ABILITIES)).split('\n')
    if line.strip()
]
if len(current_abilities) < 3:
    current_abilities = DEFAULT_ABILITIES

if st.session_state.view_mode == "评分模式":
    with st.sidebar:
        st.success(f"👤 已登录：\n{st.session_state.sb_session.user.email}")
        if st.button("🚪 退出登录", use_container_width=True):
            supabase.auth.sign_out()
            del st.session_state.sb_session
            st.rerun()
        st.markdown("---")
        st.header("⚙️ 看板配置")
        if st.button("🔄 一键重置打分", use_container_width=True):
            for key in list(st.session_state.keys()):
                if key not in [
                    "history_data", "db_loaded", "sb_session", "weight_editor_version",
                    "view_record", "delete_confirm_id", "clear_all_confirm", "view_mode"
                ]:
                    del st.session_state[key]
            st.session_state.ability_text = "\n".join(DEFAULT_ABILITIES)
            st.session_state.selected_pos_name = None
            st.rerun()
        st.markdown("---")

        with st.expander("1. 管理评价维度", expanded=False):
            new_ability_text = st.text_area(
                "维度列表 (一行一个)",
                value=st.session_state.get('ability_text', "\n".join(DEFAULT_ABILITIES)),
                height=250
            )
            if new_ability_text != st.session_state.get('ability_text', ""):
                st.session_state.ability_text = new_ability_text
                st.rerun()
        current_abilities = [
            line.strip()
            for line in st.session_state.get('ability_text', "\n".join(DEFAULT_ABILITIES)).split('\n')
            if line.strip()
        ]
        if len(current_abilities) < 3:
            st.error("⚠️ 评价维度不能少于 3 项！")
            st.stop()

        with st.expander("2. 维度权重设置", expanded=True):
            st.caption("点击下方位置，一键载入标准权重：")
            pos_names = list(POSITION_PRESETS.keys())
            col_btns = st.columns(2)
            for i, pos in enumerate(pos_names):
                with col_btns[i % 2]:
                    if st.button(pos, key=f"btn_{pos}", use_container_width=True):
                        st.session_state.selected_pos_name = pos
                        st.session_state.weight_editor_version += 1
                        st.rerun()
            default_weights = [1.0] * len(current_abilities)
            if st.session_state.selected_pos_name:
                preset = POSITION_PRESETS[st.session_state.selected_pos_name]
                for i, dim in enumerate(current_abilities):
                    default_weights[i] = preset.get(dim, 1.0)
            df_weights = pd.DataFrame({"维度": current_abilities, "权重": default_weights})
            editor_key_w = f"weight_editor_{hash(tuple(current_abilities))}_v{st.session_state.weight_editor_version}"
            edited_weights = st.data_editor(
                df_weights, hide_index=True, width="stretch", key=editor_key_w,
                column_config={"权重": st.column_config.NumberColumn("权重", min_value=0.0, max_value=10.0, step=0.1, format="%.1f")}
            )
            weight_dict = dict(zip(edited_weights["维度"], edited_weights["权重"]))

        with st.expander("3. X评级参考对象", expanded=False):
            df_ref = pd.DataFrame({
                "维度": current_abilities,
                "参考球员": [DEFAULT_REFERENCE_PLAYERS.get(dim, "") for dim in current_abilities]
            })
            editor_key = f"ref_editor_{hash(tuple(current_abilities))}_default_v1"
            edited_ref = st.data_editor(df_ref, hide_index=True, width="stretch", key=editor_key)
            ref_dict = dict(zip(edited_ref["维度"], edited_ref["参考球员"]))

        with st.expander("4. 评级说明对照表", expanded=False):
            st.markdown("""
**维度评级（雷达图内，H–X）**

| 分值 | 评级 | 释义 |
|---|---|---|
| 11.0 | **X** | 历史极境  |
| 10.5 | **S+** | 超殿堂  |
| 10.0 | **S** | 殿堂级  |
| 9.5 | **S-** | 历史级 |
| 9.0 | **A+** | 超世界级 |
| 8.5 | **A** | 世界级 |
| 8.0 | **A-** | 次世界级 |
| 7.5 | **B+** | 超洲际级 |
| 7.0 | **B** | 洲际级 |
| 6.5 | **B-** | 次洲际 |
| 6.0 | **C+** | 超国家级 |
| 5.5 | **C** | 国家级 |
| 5.0 | **C-** | 次国家级 |
| 4.5 | **D+** | 超平均 |
| 4.0 | **D** | 平均 |
| 3.5 | **D-** | 弱于平均 |
| 3.0 | **E+** | 尚可 |
| 2.5 | **E** | 稍弱 |
| 2.0 | **E-** | 弱 |
| 1.5 | **F** | 差 |
| 1.0 | **G** | 很差 |
| < 1.0 | **H** | 极差 |

---

**综合评级（基于最终总分，含长板奖励与豁免分）**

| 总分区间 | 综合评级 |
|---|---|
| **≥ 590** | **球王级** |
| **530 – 589.9** | **殿堂级** |
| **480 – 529.9** | **历史级** |
| **420 – 479.9** | **世界级** |
| **360 – 419.9** | **洲际级** |
| **280 – 359.9** | **国脚级** |
| **< 280** | **职业** |
            """)

        with st.expander("5. 维度详细说明", expanded=False):
            st.markdown(ABILITY_DESC_MD)

        with st.expander("📁 历史记录管理", expanded=True):
            if not st.session_state.history_data:
                st.info("暂无历史记录。")
            else:
                if st.session_state.get("clear_all_confirm", False):
                    st.warning("⚠️ 您确定要一键清空所有球员历史记录吗？此操作不可恢复！")
                    cc1, cc2 = st.columns(2)
                    with cc1:
                        if st.button("✅ 确认清空", type="primary", use_container_width=True, key="confirm_clear_all"):
                            if clear_all_history_from_db():
                                st.session_state.history_data = []
                                st.session_state.has_generated = False
                                st.session_state.view_record = None
                                st.session_state.view_record_id = None
                                st.session_state.clear_all_confirm = False
                                st.rerun()
                    with cc2:
                        if st.button("❌ 取消", use_container_width=True, key="cancel_clear_all"):
                            st.session_state.clear_all_confirm = False
                            st.rerun()
                else:
                    if st.button("🗑️ 清空所有历史记录", use_container_width=True, key="btn_clear_all"):
                        st.session_state.clear_all_confirm = True
                        st.rerun()

                for idx, record in enumerate(reversed(st.session_state.history_data)):
                    real_idx = len(st.session_state.history_data) - 1 - idx
                    if st.session_state.get("delete_confirm_id") == record["id"]:
                        st.warning(f"⚠️ 您确定要删除球员 **{record['player_name']}** 的历史记录吗？")
                        dc1, dc2 = st.columns(2)
                        with dc1:
                            if st.button("✅ 确认删除", type="primary", use_container_width=True,
                                         key=f"confirm_del_{record['id']}"):
                                if delete_history_from_db(record["id"]):
                                    st.session_state.history_data.pop(real_idx)
                                    if st.session_state.get("view_record_id") == record["id"]:
                                        st.session_state.has_generated = False
                                        st.session_state.view_record = None
                                        st.session_state.view_record_id = None
                                    st.session_state.delete_confirm_id = None
                                    st.rerun()
                        with dc2:
                            if st.button("❌ 取消", use_container_width=True,
                                         key=f"cancel_del_{record['id']}"):
                                st.session_state.delete_confirm_id = None
                                st.rerun()
                    else:
                        col_load, col_del = st.columns([5, 1])
                        with col_load:
                            if st.button(f"👤 {record['player_name']}", key=f"load_{idx}", use_container_width=True):
                                ensure_card_profile(record)
                                st.session_state.view_record = record
                                st.session_state.view_record_id = record["id"]
                                st.session_state.has_generated = True
                                for dim, sc in zip(record["abilities"], record["score_list"]):
                                    st.session_state[f"slider_{dim}"] = float(sc)
                                st.session_state.player_name_input = record["player_name"]
                                st.session_state.edge_color_pick = record.get("edge_color", "#d4af37")
                                st.session_state.fill_color_pick = record.get("fill_color", "#e02020")
                                st.session_state.bulk_score_input = ", ".join(
                                    f"{float(sc):g}" for sc in record["score_list"]
                                )
                                st.rerun()
                        with col_del:
                            if st.button("❌", key=f"del_{idx}", help="删除此记录"):
                                st.session_state.delete_confirm_id = record["id"]
                                st.rerun()

with st.expander("📖 点击查看：看板使用总说明", expanded=False):
    st.markdown("""
    1. 这是一个**评价非门将足球运动员**的看板。为使防守球员在某些维度分值过低，进而导致能力衡量不够直观，作者对部分进攻与防守维度做了整合，例如盘带过人/盯防。
    2. 评级的说明详见左侧边栏的 **“评级说明对照表”**（仅评分模式显示侧边栏）。
    3. **分值与评级**：分值范围为0-11，评级范围为H-X，其中雷达图的白色基准线为 10 分，若某维度达到 10.5 (S+) 或 11 (X)，图形将会**超出边缘**。
    4. **位置权重预设**：评分模式左侧边栏提供不同位置权重预设的一键载入。
    5. **云端记录**：数据已接入云端数据库并开启**账号隔离**。注册登录后，历史记录将永久保存且不同账号互相独立。
    6. **双模式切换**：顶部可一键切换「评分模式」与「展示模式」。展示模式隐藏侧边栏并启用独立展示区：左侧卡面撑满左栏，照片固定 480px 高、故事固定 276px 高（超出滚动），右侧为标签简介区与大雷达图。
    7. **队徽描边说明**：已上传队徽图片时使用 drop-shadow 沿透明 PNG 的轮廓描边/发光；若为不透明矩形图或未上传占位槽，仍按矩形显示，无法自动抠图描任意轮廓。
    8. **综合评级说明**：最终的综合评级基于**最终总分**（基础分 + 长板奖励分 + 豁免分），与单个维度的 H–X 评级是两套独立体系。
    """)

# ==========================================
# 9. 评分模式主区域
# ==========================================
if st.session_state.view_mode == "评分模式":
    col1, col2, col3 = st.columns(3)
    with col1:
        player_name = st.text_input("被评价球员姓名", key="player_name_input").strip() or "未命名球员"
    with col2:
        edge_color = st.color_picker("雷达图外线颜色", key="edge_color_pick")
    with col3:
        fill_color = st.color_picker("雷达图填充颜色", key="fill_color_pick")

    with st.expander("🚀 快速批量填充分值", expanded=False):
        st.info(f"请粘贴或输入 **{len(current_abilities)}** 个数字（用逗号或空格隔开），系统将按当前维度的顺序依次填入。例如：`10.5, 11, 9.5, 7.0...`")
        bulk_text = st.text_area("在此粘贴分值列表：", height=68, key="bulk_score_input")
        if st.button("一键填充", type="secondary"):
            nums = re.findall(r'\d+\.?\d*', bulk_text)
            if len(nums) == len(current_abilities):
                for dim, num in zip(current_abilities, nums):
                    st.session_state[f"slider_{dim}"] = float(num)
                st.success("填充成功！请检查下方滑块或点击生成。")
                st.rerun()
            else:
                st.error(f"提取到了 {len(nums)} 个数字，但当前维度有 {len(current_abilities)} 个，请检查数量是否一致。")

    with st.form("rating_form"):
        st.subheader("能力打分")
        scores = {}
        for dim in current_abilities:
            if f"slider_{dim}" not in st.session_state:
                st.session_state[f"slider_{dim}"] = 7.0
        cols = st.columns(3)
        for i, dim in enumerate(current_abilities):
            with cols[i % 3]:
                ref_name = ref_dict.get(dim, "").strip()
                display_label = f"{dim} (参考: {ref_name})" if ref_name else dim
                scores[dim] = st.slider(display_label, 0.0, 11.0, key=f"slider_{dim}")
        submitted = st.form_submit_button("生成雷达图与评级", type="primary", width="stretch")

    if submitted:
        score_list = [scores[dim] for dim in current_abilities]
        rank_list = [score_to_rank(s) for s in score_list]
        total_weight = sum(weight_dict.values())
        if total_weight == 0:
            total_weight = 1
        base_score = sum(sc * weight_dict.get(dim, 1.0) for dim, sc in zip(current_abilities, score_list))
        weighted_max_sum = sum(11.0 * weight_dict.get(dim, 1.0) for dim in current_abilities)
        weighted_avg_score = base_score / total_weight
        bonus_score = 0.0
        for dim, sc in zip(current_abilities, score_list):
            w = weight_dict.get(dim, 1.0)
            if sc >= 10.5:
                bonus_score += (sc - 10) * 1.6 * w
        exemption_score = 0.0
        group_s_plus_count = {}
        for group in ABILITY_GROUPS:
            group_key = tuple(group)
            count = 0
            for dim in group:
                if dim in current_abilities:
                    idx = current_abilities.index(dim)
                    if score_list[idx] >= 10.5:
                        count += 1
            group_s_plus_count[group_key] = count
        for dim, sc in zip(current_abilities, score_list):
            w = weight_dict.get(dim, 1.0)
            belongs_to = None
            for group in ABILITY_GROUPS:
                if dim in group:
                    belongs_to = tuple(group)
                    break
            if belongs_to and w < 1.4 and sc < 7:
                if group_s_plus_count.get(belongs_to, 0) >= 2:
                    exemption_score += (10 - sc) * 0.5 * w
        final_total_score = base_score + bonus_score + exemption_score

        display_data = []
        for dim, score, rank in zip(current_abilities, score_list, rank_list):
            ref_player = ref_dict.get(dim, "")
            ref_text = f"👉 {ref_player}" if ref_player.strip() else ""
            display_data.append({
                "维度": dim, "分值": score, "评级": rank,
                "权重": weight_dict.get(dim, 1.0), "参考对象": ref_text
            })

        old_cp = get_default_card_profile(player_name)
        if st.session_state.get("current_data") and st.session_state.current_data.get("player_name") == player_name:
            old_cp = ensure_card_profile(st.session_state.current_data)

        current_data = {
            "player_name": player_name,
            "abilities": current_abilities,
            "rank_list": rank_list,
            "score_list": score_list,
            "fill_color": fill_color,
            "edge_color": edge_color,
            "weighted_score_sum": final_total_score,
            "weighted_max_sum": weighted_max_sum,
            "weighted_avg_score": weighted_avg_score,
            "df_display": pd.DataFrame(display_data),
            "card_profile": old_cp
        }
        st.session_state.current_data = current_data
        st.session_state.has_generated = True
        st.session_state.view_record = None
        st.session_state.view_record_id = None
        st.rerun()

# ==========================================
# 10. 展示模式与结果渲染
# ==========================================
else:
    top_left, top_right = st.columns([3, 1])
    with top_left:
        if st.session_state.history_data:
            def _on_select_display_player():
                idx = st.session_state.display_hist_select
                rec = st.session_state.history_data[idx]
                ensure_card_profile(rec)
                st.session_state.view_record = rec
                st.session_state.view_record_id = rec["id"]
                st.session_state.has_generated = True

            default_idx = len(st.session_state.history_data) - 1
            cur_id = st.session_state.get("view_record_id")
            if cur_id:
                for i, r in enumerate(st.session_state.history_data):
                    if r.get("id") == cur_id:
                        default_idx = i
                        break
            elif st.session_state.get("current_data"):
                cur_name = st.session_state.current_data.get("player_name")
                for i, r in enumerate(st.session_state.history_data):
                    if r.get("player_name") == cur_name:
                        default_idx = i
                        break

            st.selectbox(
                "📁 快速切换历史球员",
                options=list(range(len(st.session_state.history_data))),
                index=default_idx,
                format_func=lambda i: st.session_state.history_data[i]["player_name"],
                key="display_hist_select",
                on_change=_on_select_display_player
            )
        else:
            st.info("暂无历史球员记录，请先在「评分模式」中创建并保存。")
    with top_right:
        st.write("")
        if st.button("🚪 退出登录", use_container_width=True, key="logout_display_mode"):
            supabase.auth.sign_out()
            del st.session_state.sb_session
            st.rerun()

if st.session_state.get("has_generated", False):
    if "save_msg" in st.session_state:
        st.success(st.session_state.save_msg)
        del st.session_state.save_msg

    if st.session_state.get("view_record"):
        data_to_show = st.session_state.view_record
        ensure_card_profile(data_to_show)
        is_history_view = True
        hist_timestamp = data_to_show.get("timestamp", "")
    elif st.session_state.get("current_data"):
        data_to_show = st.session_state.current_data
        ensure_card_profile(data_to_show)
        is_history_view = False
        hist_timestamp = ""
    else:
        data_to_show = None

    if data_to_show is not None:
        if st.session_state.view_mode == "评分模式":
            st.markdown("---")
            df_display = render_result(data_to_show)
            if is_history_view:
                st.info(f"📂 正在查看历史记录：{data_to_show['player_name']} (保存于 {hist_timestamp})")
            else:
                col_a, col_b = st.columns([1, 4])
                with col_a:
                    if st.button("💾 保存当前球员", type="primary"):
                        record_to_save = {
                            "player_name": data_to_show["player_name"],
                            "abilities": data_to_show["abilities"],
                            "rank_list": data_to_show["rank_list"],
                            "score_list": data_to_show["score_list"],
                            "fill_color": data_to_show["fill_color"],
                            "edge_color": data_to_show["edge_color"],
                            "weighted_score_sum": data_to_show["weighted_score_sum"],
                            "weighted_max_sum": data_to_show["weighted_max_sum"],
                            "weighted_avg_score": data_to_show["weighted_avg_score"],
                            "df_display": data_to_show["df_display"].to_dict(orient="records") if isinstance(data_to_show["df_display"], pd.DataFrame) else data_to_show["df_display"],
                            "card_profile": ensure_card_profile(data_to_show)
                        }
                        if save_history_to_db(record_to_save):
                            st.session_state.history_data = load_history_from_db()
                            st.session_state.save_msg = "✅ 已保存到云端数据库！"
                            st.rerun()
        else:
            render_display_mode(data_to_show)
            if is_history_view:
                st.caption(f"📂 正在查看历史记录：{data_to_show['player_name']} (保存于 {hist_timestamp})")

            save_col1, save_col2 = st.columns([1.2, 4])
            with save_col1:
                if st.button("💾 保存/更新到云端", type="primary", use_container_width=True):
                    record_to_save = {
                        "player_name": data_to_show["player_name"],
                        "abilities": data_to_show["abilities"],
                        "rank_list": data_to_show["rank_list"],
                        "score_list": data_to_show["score_list"],
                        "fill_color": data_to_show["fill_color"],
                        "edge_color": data_to_show["edge_color"],
                        "weighted_score_sum": data_to_show["weighted_score_sum"],
                        "weighted_max_sum": data_to_show["weighted_max_sum"],
                        "weighted_avg_score": data_to_show["weighted_avg_score"],
                        "df_display": data_to_show["df_display"].to_dict(orient="records") if isinstance(data_to_show["df_display"], pd.DataFrame) else data_to_show["df_display"],
                        "card_profile": ensure_card_profile(data_to_show)
                    }
                    if save_history_to_db(record_to_save):
                        st.session_state.history_data = load_history_from_db()
                        st.session_state.save_msg = "✅ 展示卡面与评分已保存到云端数据库！"
                        st.rerun()

            render_card_editor(data_to_show, ensure_card_profile(data_to_show))

        st.markdown("### 📥 导出数据表")
        df_export = data_to_show["df_display"]
        if isinstance(df_export, list):
            df_export = pd.DataFrame(df_export)
        csv_bytes = df_export.to_csv(index=False).encode('utf-8-sig')
        st.download_button(
            label="📊 下载评分数据 (CSV)",
            data=csv_bytes,
            file_name=f"{data_to_show['player_name']}_评分数据.csv",
            mime="text/csv",
            use_container_width=False
        )
