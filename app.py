import base64
import json
import os
import sqlite3
import threading
import uuid
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import (
    Flask,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from markupsafe import Markup
from werkzeug.security import check_password_hash, generate_password_hash


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
UPLOAD_DIR = ROOT / "static" / "uploads"
DB_PATH = DATA_DIR / "artcoach.sqlite3"
RUNTIME_CONFIG = DATA_DIR / "runtime_config.json"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}


app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("APP_SECRET_KEY", "dev-artcoach-secret")
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
app.config["UPLOAD_DIR"] = UPLOAD_DIR


@app.template_filter("loads_json")
def loads_json_filter(value):
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return []


@app.template_filter("clean_md")
def clean_markdown_filter(value):
    if value is None:
        return ""
    text = str(value)
    replacements = {
        "**": "",
        "__": "",
        "### ": "",
        "## ": "",
        "# ": "",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text


TECHNIQUES = [
    {
        "slug": "hatching-light",
        "name": "排线明暗",
        "age": "7-10岁",
        "theme": "画一个有立体感的苹果",
        "color": "#f97316",
        "goal": "学会用排线表现亮部、灰部和暗部。",
        "steps": [
            "先找光从哪里来，用小箭头标出来。",
            "轻轻画出苹果轮廓，先不要急着涂黑。",
            "暗部用同一个方向排线，一层一层慢慢加深。",
            "在亮部和暗部中间补一层浅灰，让过渡更自然。",
        ],
        "mistakes": ["阴影边界太硬", "排线方向混乱", "一开始就画得太黑"],
        "micro_task": "5分钟内只练一个苹果的右下角阴影，不追求完整成品。",
    },
    {
        "slug": "line-control",
        "name": "线条控制",
        "age": "6-9岁",
        "theme": "让线条更稳、更有方向",
        "color": "#22c55e",
        "goal": "练习长线、短线、曲线的稳定控制。",
        "steps": [
            "先用手腕放松画三条长线。",
            "再画一组短线，保持间距差不多。",
            "最后画曲线，注意起笔和收笔不要太重。",
        ],
        "mistakes": ["线条断断续续", "起笔太重", "曲线忽然变尖"],
        "micro_task": "画3组不同方向的线条，每组30秒。",
    },
    {
        "slug": "composition",
        "name": "基础构图",
        "age": "9-12岁",
        "theme": "把主体放在更舒服的位置",
        "color": "#3b82f6",
        "goal": "理解主体、留白和前后关系。",
        "steps": [
            "先确定画面里最重要的主体。",
            "用很轻的线圈出主体位置。",
            "给主体周围留出呼吸空间。",
            "加入一个前景或背景，让画面更有层次。",
        ],
        "mistakes": ["主体太小", "画面太满", "所有物体排成一条线"],
        "micro_task": "同一个主题画3个小构图，每个只用1分钟。",
    },
]


EXTRA_TECHNIQUE_DATA = [
    ("shape-basic", "基础造型", "6-8岁", "用圆形、方形、三角形概括物体", "#fb7185", "把复杂物体先变成简单大形。", "画3个物体的大形，不画细节。"),
    ("animal-simple", "动物简笔", "6-9岁", "用几何形画小动物", "#f59e0b", "学习动物头身比例和特征抓取。", "用圆和椭圆画一只小猫。"),
    ("plant-leaf", "植物叶片", "6-10岁", "观察叶脉和叶片方向", "#22c55e", "用线条表现叶子的生长方向。", "画5片不同方向的叶子。"),
    ("flower-detail", "花朵细节", "7-10岁", "花瓣、花蕊和整体关系", "#ec4899", "让花朵细节服务整体造型。", "只练一朵花的花瓣层次。"),
    ("brush-ink", "毛笔控笔", "7-12岁", "中锋、侧锋、起笔收笔", "#64748b", "掌握毛笔线条的粗细和方向。", "练10条粗细变化线。"),
    ("ink-bamboo", "水墨竹叶", "8-12岁", "一笔画竹叶", "#16a34a", "用毛笔方向表现竹叶姿态。", "练8片不同角度的竹叶。"),
    ("watercolor-wash", "水彩平涂", "7-12岁", "均匀铺色和控制水量", "#38bdf8", "让颜色干净、边缘自然。", "画3个从浅到深的色块。"),
    ("watercolor-gradient", "水彩渐变", "8-12岁", "从深到浅的过渡", "#06b6d4", "理解水分和颜色浓度。", "画一条蓝色渐变带。"),
    ("oil-pastel", "油画棒叠色", "6-10岁", "叠加、混色和肌理", "#f97316", "用叠色表现更丰富的表面。", "用两种颜色叠一个水果。"),
    ("color-warmcool", "冷暖色", "8-12岁", "冷色和暖色表达情绪", "#8b5cf6", "用颜色表现安静或热闹。", "画同一棵树的冷暖两版。"),
    ("color-match", "配色入门", "8-12岁", "主色、辅助色、点缀色", "#eab308", "让画面颜色更有主次。", "为小房子选3个颜色。"),
    ("perspective-one", "一点透视", "10-15岁", "消失点和道路空间", "#0ea5e9", "表现道路、房间的远近。", "画一条通向远方的小路。"),
    ("space-overlap", "遮挡关系", "7-11岁", "前后层次和物体遮挡", "#14b8a6", "用遮挡表现空间。", "画前后两个杯子。"),
    ("portrait-ratio", "人物比例", "9-15岁", "头身、五官位置", "#a855f7", "理解人物大比例。", "画一个正面头像辅助线。"),
    ("hand-basic", "手部入门", "10-15岁", "手掌大形和手指方向", "#f43f5e", "先抓大形，不急着画指甲。", "画一只张开的手的大形。"),
    ("cartoon-face", "卡通表情", "6-12岁", "眼睛、嘴巴和情绪", "#fb923c", "用五官变化表现心情。", "画开心、生气、惊讶3种表情。"),
    ("storyboard", "故事分镜", "9-15岁", "三格画讲一个故事", "#4f46e5", "用画面顺序表达事件。", "画起因、经过、结果三格。"),
    ("landscape-layer", "风景层次", "8-12岁", "前景、中景、远景", "#65a30d", "让风景有空间深度。", "画一张有三层远近的草地。"),
    ("sky-cloud", "天空云朵", "6-10岁", "云的外形和明暗", "#60a5fa", "画出云朵的轻和软。", "画3朵不同形状的云。"),
    ("object-shadow", "物体投影", "8-12岁", "投影方向和深浅", "#78716c", "用投影让物体站在桌面上。", "给一个球加投影。"),
    ("texture-wood", "木纹肌理", "9-15岁", "重复线条和纹理方向", "#b45309", "表现木头表面。", "画一小块木板纹理。"),
    ("texture-fur", "毛发肌理", "8-12岁", "短线表现动物毛发", "#92400e", "用方向表现毛发生长。", "画一小块小狗毛发。"),
    ("texture-glass", "玻璃质感", "10-15岁", "高光、透明和边缘", "#67e8f9", "理解透明物体的亮边。", "画一个简单玻璃杯。"),
    ("sketch-speed", "速写观察", "10-15岁", "快速抓动作和大形", "#334155", "先抓整体动态。", "30秒画一个坐姿大形。"),
    ("creative-composition", "创意构图", "9-15岁", "夸张视角和主题表达", "#db2777", "让画面更有想象力。", "同一主题画3个构图草案。"),
    ("poster-title", "海报标题", "10-15岁", "文字和画面的关系", "#dc2626", "让标题成为画面一部分。", "为环保主题设计标题位置。"),
    ("pattern-design", "纹样设计", "7-12岁", "重复、变化和节奏", "#7c3aed", "用重复图案装饰画面。", "设计一条边框纹样。"),
    ("clay-color", "黏土配色", "6-10岁", "颜色和形体组合", "#f472b6", "从二维迁移到立体创作。", "设计一个三色小蛋糕。"),
    ("digital-layer", "数字绘画图层", "10-15岁", "草稿、线稿、上色分层", "#2563eb", "理解图层工作流。", "说出草稿层和上色层的区别。"),
    ("art-appreciation", "作品欣赏", "8-15岁", "看懂主题、色彩和情绪", "#0891b2", "学习用语言描述作品。", "给一幅作品说3个观察点。"),
]

for slug, name, age, theme, color, goal, micro_task in EXTRA_TECHNIQUE_DATA:
    if not any(item["slug"] == slug for item in TECHNIQUES):
        TECHNIQUES.append(
            {
                "slug": slug,
                "name": name,
                "age": age,
                "theme": theme,
                "color": color,
                "goal": goal,
                "steps": [
                    "先观察主题，找出最大的形状或最重要的部分。",
                    "用很轻的线做第一遍，不急着画细节。",
                    "只选择一个局部重点练习。",
                    "最后对照目标，说出一个做得好和一个要改的地方。",
                ],
                "mistakes": ["一开始画太细", "没有先看整体", "修改时一次改太多"],
                "micro_task": micro_task,
            }
        )

LESSON_FIXES = {
    "color-warmcool": {
        "theme": "同一场景画出冷色版和暖色版",
        "goal": "理解红橙黄偏暖、蓝绿紫偏冷，并用冷暖色表达安静或热闹的情绪。",
        "steps": ["把纸分成左右两栏，先画同一个简单场景。", "左边只用蓝、绿、紫等冷色，表现安静或夜晚。", "右边只用红、橙、黄等暖色，表现阳光或热闹。", "最后比较两幅画，说出哪边更冷、哪边更暖。"],
        "mistakes": ["冷暖色混在一起", "两边场景不一致", "只涂颜色不表达情绪"],
        "micro_task": "画同一棵树的冷色版和暖色版，各用 3 种颜色。",
    },
    "color-match": {
        "theme": "为小房子设计主色、辅助色和点缀色",
        "goal": "学会让一种颜色当主角，其他颜色辅助画面，而不是所有颜色都抢眼。",
        "steps": ["先选一种主色，占画面最大面积。", "再选一种辅助色，用在屋顶或背景。", "最后选一种点缀色，只放在门窗、花朵等小地方。", "检查画面是否有主次，不要超过 4 种主要颜色。"],
        "mistakes": ["颜色太多", "没有主色", "点缀色面积太大"],
        "micro_task": "给同一座小房子设计两套配色方案。",
    },
    "composition": {
        "theme": "把主体放在更舒服的位置",
        "goal": "理解主体、留白、重心和前后关系，让画面不挤、不散。",
        "steps": ["先画 3 个小构图格，不急着画大图。", "把主体分别放在中间、偏左、偏右试一试。", "给主体周围留出呼吸空间。", "选择最舒服的一张再画正式稿。"],
        "mistakes": ["主体太小", "画面太满", "所有东西排成一条线"],
        "micro_task": "同一主题画 3 个小构图，每个只用 2 分钟。",
    },
    "perspective-one": {
        "theme": "画一条通向远方的小路",
        "goal": "理解地平线、消失点和近大远小。",
        "steps": ["先画一条地平线。", "在地平线上点一个消失点。", "从纸张下方两侧向消失点连线，形成道路边缘。", "沿道路两侧加入树或路灯，越远越小。"],
        "mistakes": ["没有消失点", "远处物体没有变小", "线没有汇聚到同一点"],
        "micro_task": "画一条小路和 6 棵由大到小的树。",
    },
    "object-shadow": {
        "theme": "给一个球体加上投影",
        "goal": "理解光源方向、物体暗部和桌面投影的关系。",
        "steps": ["先画球体轮廓，并标出光从哪边来。", "背光侧轻轻排线，形成暗部。", "在球体下方画椭圆形投影。", "靠近球体的投影更深，远处更浅。"],
        "mistakes": ["投影方向和光源相反", "投影边缘太硬", "球体没有暗部"],
        "micro_task": "给一个圆球画 3 种不同方向的投影。",
    },
    "watercolor-wash": {
        "theme": "均匀铺一块干净色面",
        "goal": "控制水量，让颜色平整、边缘自然、不脏不花。",
        "steps": ["先用清水轻轻打湿色块区域。", "调一份足够的颜色，不要中途频繁换色。", "从上到下平稳铺色，笔触方向一致。", "未干前不要反复来回刷。"],
        "mistakes": ["水太多形成水痕", "来回刷导致颜色脏", "颜色不够一次用"],
        "micro_task": "画 3 个边缘干净的蓝色色块。",
    },
    "watercolor-gradient": {
        "theme": "画一条从深到浅的渐变带",
        "goal": "理解水分和颜料浓度如何影响深浅过渡。",
        "steps": ["第一格用较浓的颜色。", "第二格加一点清水，让颜色变浅。", "继续加水，让每一格逐渐变淡。", "检查过渡是否自然，不要突然断层。"],
        "mistakes": ["深浅跳跃太大", "水痕明显", "颜色混脏"],
        "micro_task": "画一条 5 格蓝色渐变条。",
    },
    "oil-pastel": {
        "theme": "用油画棒叠出水果表面",
        "goal": "学会叠色、混色和保留高光，让表面更丰富。",
        "steps": ["先用浅色铺底。", "在暗部叠加深一号颜色。", "用相邻颜色轻轻混合边界。", "保留一小块高光，不要全部涂满。"],
        "mistakes": ["颜色压得太死", "没有高光", "叠色没有方向"],
        "micro_task": "用两种颜色叠一个橙子。",
    },
    "flower-detail": {
        "theme": "让花瓣、花蕊和叶片服务整体",
        "goal": "增加细节但不让画面变乱，理解细节和整体的关系。",
        "steps": ["先画花朵大形和茎的位置。", "给每朵花加 3-5 条花瓣纹理。", "叶片用方向线表示生长方向。", "细节只加在重点花朵上，不要每处都画满。"],
        "mistakes": ["每朵花细节一样多", "花瓣纹理方向乱", "叶片和茎没有关系"],
        "micro_task": "只练一朵花的花瓣层次和花蕊细节。",
    },
    "plant-leaf": {
        "theme": "观察叶脉和叶片方向",
        "goal": "用主叶脉和侧叶脉表现叶片的生长方向。",
        "steps": ["先画主茎方向。", "从主茎两侧画出不同大小的叶片。", "每片叶先画主叶脉，再画侧叶脉。", "叶片方向要跟着茎生长，不要随意摆放。"],
        "mistakes": ["叶脉方向乱", "叶片大小完全一样", "叶片和茎脱节"],
        "micro_task": "画 6 片不同方向的叶子。",
    },
    "texture-wood": {
        "theme": "画一块木板的木纹",
        "goal": "用重复曲线和粗细变化表现木头纹理。",
        "steps": ["先画木板外形。", "用长曲线画出木纹方向。", "加入一两个年轮结点。", "线条疏密要有变化，不要平均排满。"],
        "mistakes": ["纹理方向不统一", "线条太平均", "没有木结特征"],
        "micro_task": "画一块带木结的木板纹理。",
    },
    "texture-fur": {
        "theme": "用短线表现动物毛发",
        "goal": "理解毛发方向，短线要跟着身体结构走。",
        "steps": ["先画动物局部大形。", "沿着身体方向画短线。", "亮部短线少，暗部短线密。", "不同区域的毛发方向要有变化。"],
        "mistakes": ["毛发像杂草", "方向不跟身体走", "每处疏密一样"],
        "micro_task": "画一小块小狗毛发。",
    },
    "texture-glass": {
        "theme": "画一个简单玻璃杯",
        "goal": "用边缘线、高光和透明重叠表现玻璃质感。",
        "steps": ["先画杯口椭圆和杯身外形。", "边缘线比中间线更清楚。", "保留竖向高光。", "杯底和重叠处稍微加深。"],
        "mistakes": ["全部线一样重", "没有高光", "画得像普通杯子不透明"],
        "micro_task": "画一个带高光的透明杯。",
    },
    "storyboard": {
        "theme": "三格画讲一个小故事",
        "goal": "用起因、经过、结果表达事件顺序。",
        "steps": ["把纸分成三格。", "第一格画故事发生前。", "第二格画动作或转折。", "第三格画结果。", "每格只画最重要的信息。"],
        "mistakes": ["三格内容重复", "没有转折", "细节太多看不懂"],
        "micro_task": "画“种下一颗种子”的三格故事。",
    },
    "poster-title": {
        "theme": "让标题成为海报的一部分",
        "goal": "学习文字大小、位置和画面主体的关系。",
        "steps": ["先确定海报主题。", "给标题留出明确位置。", "标题要比普通文字更醒目。", "图像和文字不要互相遮挡。"],
        "mistakes": ["标题太小", "文字压住主体", "颜色和背景太接近"],
        "micro_task": "为环保主题设计一个标题位置。",
    },
}

for item in TECHNIQUES:
    if item["slug"] in LESSON_FIXES:
        item.update(LESSON_FIXES[item["slug"]])


GENERAL_AGENT = {
    "slug": "ai-agent",
    "name": "AI 绘画诊断智能体",
    "age": "6-12岁",
    "theme": "自由作品多维诊断",
    "color": "#8b5cf6",
    "goal": "不限定绘画主题，从构图、线条、造型、明暗、色彩和表达等方面给出清晰建议。",
    "steps": [
        "先完整观察作品主题和孩子想表达的内容。",
        "再从构图、线条、造型、明暗、色彩、创意表达等维度诊断。",
        "每个维度只给最关键的一条建议。",
        "最后生成下一次可执行的练习计划。",
    ],
    "mistakes": ["构图不够稳定", "线条控制不均", "主体结构不清楚", "颜色关系混乱"],
    "micro_task": "选择最需要提升的一个维度，做 5-8 分钟局部修改练习。",
}


def ensure_dirs():
    DATA_DIR.mkdir(exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    ensure_dirs()
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('student','teacher','parent')),
            child_name TEXT,
            avatar_path TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            technique_slug TEXT NOT NULL,
            target_age TEXT NOT NULL,
            description TEXT NOT NULL,
            due_text TEXT NOT NULL,
            teacher_id INTEGER,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS submissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            task_id INTEGER,
            technique_slug TEXT NOT NULL,
            title TEXT NOT NULL,
            image_path TEXT NOT NULL,
            reflection TEXT,
            ai_feedback TEXT NOT NULL,
            ai_status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id),
            FOREIGN KEY(task_id) REFERENCES tasks(id)
        );

        CREATE TABLE IF NOT EXISTS question_bank (
            id INTEGER PRIMARY KEY,
            level INTEGER NOT NULL,
            category TEXT NOT NULL,
            qtype TEXT NOT NULL,
            stem TEXT NOT NULL,
            options TEXT NOT NULL,
            answer TEXT NOT NULL,
            explanation TEXT NOT NULL,
            image_kind TEXT
        );

        CREATE TABLE IF NOT EXISTS quiz_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            level INTEGER NOT NULL,
            correct INTEGER NOT NULL,
            score INTEGER NOT NULL,
            passed INTEGER NOT NULL,
            answers TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS ai_questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            question TEXT NOT NULL,
            image_path TEXT,
            answer TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS ai_conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            mode TEXT NOT NULL,
            title TEXT NOT NULL,
            image_path TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS ai_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            image_path TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(conversation_id) REFERENCES ai_conversations(id)
        );

        CREATE TABLE IF NOT EXISTS point_redemptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            item_name TEXT NOT NULL,
            cost INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS star_redemptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            item_name TEXT NOT NULL,
            cost INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS chat_rooms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            room_type TEXT NOT NULL,
            creator_id INTEGER,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chat_members (
            room_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (room_id, user_id),
            FOREIGN KEY(room_id) REFERENCES chat_rooms(id),
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            image_path TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(room_id) REFERENCES chat_rooms(id),
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        """
    )
    ensure_column(db, "users", "avatar_path", "TEXT")
    ensure_column(db, "chat_rooms", "creator_id", "INTEGER")
    seed_if_empty(db)
    seed_questions_if_needed(db)
    seed_chat_if_needed(db)
    ensure_chat_members(db)
    db.close()


def ensure_column(db, table, column, definition):
    columns = [row["name"] for row in db.execute(f"PRAGMA table_info({table})").fetchall()]
    if column not in columns:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        db.commit()


def seed_if_empty(db):
    count = db.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
    if count:
        return
    now = datetime.now().isoformat(timespec="seconds")
    users = [
        ("林老师", "teacher@demo.com", "teacher", None),
        ("小鹿", "student@demo.com", "student", None),
        ("小鹿妈妈", "parent@demo.com", "parent", "小鹿"),
    ]
    for name, email, role, child_name in users:
        db.execute(
            "INSERT INTO users (name,email,password_hash,role,child_name,created_at) VALUES (?,?,?,?,?,?)",
            (name, email, generate_password_hash("123456"), role, child_name, now),
        )
    teacher_id = db.execute("SELECT id FROM users WHERE role='teacher'").fetchone()["id"]
    db.execute(
        """
        INSERT INTO tasks (title, technique_slug, target_age, description, due_text, teacher_id, created_at)
        VALUES (?,?,?,?,?,?,?)
        """,
        (
            "排线明暗：让苹果鼓起来",
            "hatching-light",
            "7-10岁",
            "上传一张苹果草图，重点练习右下角阴影的排线方向和明暗过渡。",
            "本周五前",
            teacher_id,
            now,
        ),
    )
    db.commit()


def seed_questions_if_needed(db):
    count = db.execute("SELECT COUNT(*) AS c FROM question_bank").fetchone()["c"]
    if count >= 10000:
        return
    db.execute("DELETE FROM question_bank")
    categories = [
        ("工具材料", ["铅笔", "水彩笔", "油画棒", "毛笔", "调色盘"]),
        ("线条控制", ["直线", "曲线", "短线", "排线", "轮廓线"]),
        ("构图基础", ["主体", "留白", "前景", "背景", "画面重心"]),
        ("色彩知识", ["主色", "冷暖色", "对比色", "邻近色", "灰度"]),
        ("明暗体积", ["光源", "亮部", "暗部", "投影", "过渡灰"]),
        ("造型结构", ["大形", "比例", "局部", "遮挡", "细节"]),
        ("中国画入门", ["中锋", "侧锋", "宣纸", "墨色", "留白"]),
        ("作品欣赏", ["主题", "情绪", "节奏", "风格", "故事性"]),
    ]
    question_templates = [
        ("画面里最重要、最想让别人先看到的部分通常叫做什么？", ["主体", "边框", "水印", "橡皮"], "主体", "主体是画面第一眼要看到的重点。"),
        ("用很多方向接近的短线表现阴影，这种练习更接近哪种技法？", ["排线", "拓印", "拼贴", "剪纸"], "排线", "排线常用来表现明暗、方向和体积。"),
        ("如果画苹果想更立体，最应该先确定什么？", ["光从哪里来", "纸有多大", "笔盒颜色", "桌子高度"], "光从哪里来", "光源决定亮部、暗部和投影的位置。"),
        ("儿童初学毛笔画竹叶时，更适合先练习什么？", ["一笔的起收和方向", "复杂山水全景", "大量题字", "印章收藏"], "一笔的起收和方向", "毛笔入门要先控制起笔、行笔和收笔。"),
        ("画面太满时，通常可以通过什么改善？", ["增加留白", "把所有地方涂满", "只用黑色", "不断加边框"], "增加留白", "留白能让主体更突出，也让画面更透气。"),
        ("黑白铅笔画中，表现层次最重要的是控制什么？", ["明暗变化", "纸张品牌", "尺子长度", "橡皮形状"], "明暗变化", "黑白作品主要靠明暗层次表现空间和体积。"),
        ("画远处的物体时，通常会比近处物体看起来怎样？", ["更小、更淡", "更大、更黑", "一样大", "一定红色"], "更小、更淡", "远近关系会影响大小、清晰度和颜色强弱。"),
        ("想让线条更稳定，下面哪种练习更合适？", ["慢速画长线", "闭眼乱画", "一直换笔", "只看答案"], "慢速画长线", "慢速长线可以帮助孩子观察手部控制。"),
        ("水彩上色时，如果想颜色更浅，可以怎么做？", ["多加水", "加更多黑色", "反复用橡皮擦", "把纸折起来"], "多加水", "水彩通过水分控制透明度和深浅。"),
        ("看作品时说“我感到很安静”，这是在描述作品的什么？", ["情绪表达", "纸张厚度", "价格", "尺寸"], "情绪表达", "作品不仅有技法，也有情绪和表达。"),
    ]
    rows = []
    qid = 1
    for level in range(1, 1001):
        difficulty = "入门" if level <= 250 else "进阶" if level <= 650 else "挑战" if level <= 900 else "大师"
        for slot in range(10):
            category, keywords = categories[(level + slot) % len(categories)]
            stem, options, answer, explanation = question_templates[(level * 3 + slot) % len(question_templates)]
            keyword = keywords[(level + slot * 2) % len(keywords)]
            qtype = "choice" if slot % 3 else "blank"
            if qtype == "blank":
                stem = f"【第{level}关·{difficulty}】{category}：{stem}（关键词：{keyword}）"
            else:
                stem = f"【第{level}关·{difficulty}】{stem}"
            image_kind = None
            if slot in {2, 7}:
                image_kind = ["composition", "line", "color", "light"][(level + slot) % 4]
                stem += " 请结合示例图判断。"
            rows.append(
                (
                    qid,
                    level,
                    category,
                    qtype,
                    stem,
                    json.dumps(options, ensure_ascii=False),
                    answer,
                    explanation,
                    image_kind,
                )
            )
            qid += 1
    db.executemany(
        """
        INSERT INTO question_bank
        (id, level, category, qtype, stem, options, answer, explanation, image_kind)
        VALUES (?,?,?,?,?,?,?,?,?)
        """,
        rows,
    )
    db.commit()


def seed_chat_if_needed(db):
    count = db.execute("SELECT COUNT(*) AS c FROM chat_rooms").fetchone()["c"]
    if count:
        return
    now = datetime.now().isoformat(timespec="seconds")
    rooms = [("综合交流群", "class"), ("孩子提问区", "help"), ("家校共育群", "family")]
    for name, room_type in rooms:
        db.execute(
            "INSERT INTO chat_rooms (name, room_type, creator_id, created_at) VALUES (?,?,?,?)",
            (name, room_type, None, now),
        )
    room_id = db.execute("SELECT id FROM chat_rooms WHERE name='综合交流群'").fetchone()["id"]
    users = db.execute("SELECT id FROM users").fetchall()
    rooms = db.execute("SELECT id FROM chat_rooms").fetchall()
    for room in rooms:
        for user in users:
            db.execute(
                "INSERT OR IGNORE INTO chat_members (room_id,user_id,created_at) VALUES (?,?,?)",
                (room["id"], user["id"], now),
            )
    teacher = db.execute("SELECT id FROM users WHERE role='teacher' LIMIT 1").fetchone()
    if teacher:
        db.execute(
            "INSERT INTO chat_messages (room_id,user_id,content,image_path,created_at) VALUES (?,?,?,?,?)",
            (room_id, teacher["id"], "欢迎大家在这里交流作品问题，可以发文字，也可以上传作品照片提问。", None, now),
        )
    db.commit()


def ensure_chat_members(db):
    member_count = db.execute("SELECT COUNT(*) AS c FROM chat_members").fetchone()["c"]
    if member_count:
        return
    now = datetime.now().isoformat(timespec="seconds")
    rooms = db.execute("SELECT id FROM chat_rooms").fetchall()
    users = db.execute("SELECT id FROM users").fetchall()
    for room in rooms:
        for user in users:
            db.execute(
                "INSERT OR IGNORE INTO chat_members (room_id,user_id,created_at) VALUES (?,?,?)",
                (room["id"], user["id"], now),
            )
    db.commit()


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return get_db().execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()


def user_initial(name):
    return (name or "画")[:1]


def public_user(user):
    return {
        "id": user["id"],
        "name": user["name"],
        "role": user["role"],
        "avatar_path": user["avatar_path"] if "avatar_path" in user.keys() else None,
        "initial": user_initial(user["name"]),
    }


@app.before_request
def load_user():
    g.user = current_user()


def login_required(role=None):
    def decorator(fn):
        def wrapper(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("login"))
            if role and g.user["role"] != role:
                flash("当前账号没有访问这个页面的权限。", "warning")
                return redirect(url_for("dashboard"))
            return fn(*args, **kwargs)

        wrapper.__name__ = fn.__name__
        return wrapper

    return decorator


def technique_by_slug(slug):
    if slug == GENERAL_AGENT["slug"]:
        return GENERAL_AGENT
    return next((item for item in TECHNIQUES if item["slug"] == slug), TECHNIQUES[0])


COURSE_PATHS = [
    {
        "slug": "starter",
        "name": "启蒙线条路径",
        "age": "6-8岁",
        "theme": "从敢下笔到线条稳定",
        "color": "#22c55e",
        "lessons": ["line-control", "shape-basic", "animal-simple", "plant-leaf"],
    },
    {
        "slug": "advance",
        "name": "造型进阶路径",
        "age": "9-10岁",
        "theme": "从简单外形到结构关系",
        "color": "#3b82f6",
        "lessons": ["composition", "perspective-one", "object-shadow", "portrait-ratio"],
    },
    {
        "slug": "creator",
        "name": "创作表达路径",
        "age": "11-12岁",
        "theme": "从技法练习到个人表达",
        "color": "#f97316",
        "lessons": ["storyboard", "color-warmcool", "creative-composition", "poster-title"],
    },
]


AI_AGENTS = [
    ("technique", "技法教练", "拆解线条、构图、明暗、色彩等练习步骤", "适合：不知道怎么开始练"),
    ("diagnosis", "作品诊断师", "围绕一张作品持续追问并生成修改计划", "适合：上传作品后想知道哪里改"),
    ("planner", "课程规划师", "根据作品反馈和错题推荐下一节课", "适合：不知道下一步练什么"),
    ("teacher", "教师助教", "汇总班级薄弱点并生成课堂讲评", "适合：老师备课和讲评"),
    ("parent", "家长陪练顾问", "把专业反馈转成温和陪练话术", "适合：家长陪孩子练 10 分钟"),
]


REFERENCE_STANDARDS = {
    "composition": ["主体位置明确", "画面留白舒服", "前后关系清楚"],
    "line": ["线条连续稳定", "粗细有变化", "方向服务造型"],
    "shape": ["大形准确", "比例协调", "细节不抢主体"],
    "color": ["主色统一", "冷暖有对比", "颜色边界干净"],
    "light": ["亮灰暗分明", "过渡自然", "投影方向一致"],
}


def reference_for_technique(technique):
    name = technique["name"]
    if any(key in name for key in ["色", "水彩", "油画"]):
        kind = "color"
    elif any(key in name for key in ["明暗", "光", "阴影"]):
        kind = "light"
    elif any(key in name for key in ["构图", "透视"]):
        kind = "composition"
    elif any(key in name for key in ["造型", "人物", "动物"]):
        kind = "shape"
    else:
        kind = "line"
    return {
        "kind": kind,
        "title": f"{technique['name']}合格参考作品",
        "standards": REFERENCE_STANDARDS[kind],
        "note": "这不是唯一答案，而是一张达到本课目标的合格示例。孩子可以有自己的风格，但需要满足本课核心标准。",
    }


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_upload(file):
    if not file or file.filename == "":
        raise ValueError("请先选择一张绘画作品图片。")
    if not allowed_file(file.filename):
        raise ValueError("仅支持 png、jpg、jpeg、webp 格式。")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    ext = file.filename.rsplit(".", 1)[1].lower()
    filename = f"{uuid.uuid4().hex}.{ext}"
    path = UPLOAD_DIR / filename
    file.save(path)
    return f"uploads/{filename}", path


def fallback_feedback(technique, reflection=""):
    is_general = technique["slug"] == GENERAL_AGENT["slug"]
    base = {
        "technique": technique["name"],
        "age_group": technique["age"],
        "observation": (
            "这是一份自由绘画作品，系统会从多个绘画维度帮助孩子找到下一步最值得练的地方。"
            if is_general
            else f"这是一份围绕“{technique['name']}”的练习作品，已经能看出孩子在尝试完成技法目标。"
        ),
        "strengths": ["主题比较明确，愿意把想法画出来。", "已经开始关注线条、位置或明暗变化。"],
        "main_problem": f"目前最需要聚焦的是：{technique['mistakes'][0]}。",
        "problem_location": "请重点观察画面主体附近或阴影过渡区域。",
        "next_action": "下一次先不要修改整张画，只选择一个小区域，按老师给的步骤重新练一遍。",
        "micro_practice": technique["micro_task"],
        "encouragement": "你已经完成了一次认真观察和练习，下一步只改一个小地方就会更清楚。",
        "teacher_advice": "建议教师下次先示范一个局部修改过程，再让学生独立完成同类练习。",
        "parent_advice": "陪练时多问“你想先改哪里”，不要直接评价像不像，鼓励孩子说出自己的修改理由。",
        "safety_note": "AI 只做技法反馈，不代替孩子完成作品。",
        "reflection_hint": reflection or "我今天学会了一个让画面更清楚的小方法。",
    }
    if is_general:
        base["dimension_scores"] = [
            {"name": "构图", "level": "需加强", "problem": "主体位置和留白关系还可以更稳定。", "advice": "先用很轻的线圈出主体位置，再决定背景。"},
            {"name": "线条", "level": "发展中", "problem": "线条轻重变化不够有意识。", "advice": "练一组慢速长线，注意起笔和收笔。"},
            {"name": "造型", "level": "发展中", "problem": "主体结构还可以更清楚。", "advice": "先用圆形、方形等大形概括，再补细节。"},
            {"name": "明暗", "level": "需加强", "problem": "亮部和暗部的区别还不明显。", "advice": "只选一个角落加一层浅灰过渡。"},
            {"name": "色彩", "level": "观察中", "problem": "颜色主次关系可以更明确。", "advice": "先确定一个主色，再加两个辅助色。"},
            {"name": "创意表达", "level": "不错", "problem": "想法已经出现，可以再讲清楚故事。", "advice": "给作品起一个名字，并说一句想表达什么。"},
        ]
        base["priority_plan"] = ["先调整主体位置", "再统一线条方向", "最后补充一个明暗层次"]
    return base


def runtime_value(name, default=None):
    value = os.environ.get(name)
    if value:
        return value
    if RUNTIME_CONFIG.exists():
        try:
            config = json.loads(RUNTIME_CONFIG.read_text(encoding="utf-8-sig"))
            return config.get(name, default)
        except (OSError, json.JSONDecodeError):
            return default
    return default


def extract_json(text):
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        cleaned = cleaned.replace("json\n", "", 1).replace("JSON\n", "", 1)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def listify(value, fallback=None):
    if value is None:
        return fallback or []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str):
        parts = [part.strip(" -•\n\t") for part in value.replace("；", "\n").replace("。", "\n").split("\n")]
        parts = [part for part in parts if part]
        return parts or ([value] if value else fallback or [])
    return [str(value)]


def normalize_feedback(feedback, technique):
    base = fallback_feedback(technique)
    base.update(feedback or {})
    base["strengths"] = listify(base.get("strengths"), fallback=["愿意表达自己的想法。"])
    base["priority_plan"] = listify(base.get("priority_plan"), fallback=[])
    dims = base.get("dimension_scores")
    if isinstance(dims, str):
        dims = []
    if not isinstance(dims, list):
        dims = []
    normalized_dims = []
    for item in dims:
        if isinstance(item, dict):
            normalized_dims.append(
                {
                    "name": str(item.get("name", "综合")),
                    "level": str(item.get("level", "发展中")),
                    "problem": str(item.get("problem", "需要继续观察。")),
                    "advice": str(item.get("advice", "选择一个小区域先修改。")),
                }
            )
    base["dimension_scores"] = normalized_dims
    for key in [
        "technique",
        "age_group",
        "observation",
        "main_problem",
        "problem_location",
        "next_action",
        "micro_practice",
        "encouragement",
        "teacher_advice",
        "parent_advice",
        "safety_note",
        "reflection_hint",
    ]:
        if isinstance(base.get(key), list):
            base[key] = "；".join(str(item) for item in base[key])
        elif base.get(key) is None:
            base[key] = ""
    return base


def call_zhipu_text(question, image_file=None, mimetype=None, history=None):
    api_key = runtime_value("ZHIPUAI_API_KEY")
    if not api_key:
        return (
            "可以先根据绘画目标选择工具：儿童线稿适合铅笔或勾线笔，水彩适合圆头水彩笔，国画花鸟入门适合兼毫或羊毫小号毛笔。"
            "如果不确定，就先说明你想画什么、纸张大小和颜料类型。"
        )
    endpoint = runtime_value(
        "ZHIPUAI_ENDPOINT", "https://open.bigmodel.cn/api/paas/v4/chat/completions"
    )
    model = runtime_value("ZHIPUAI_TEXT_MODEL", runtime_value("ZHIPUAI_MODEL", "glm-4v-plus"))
    content = [{"type": "text", "text": question}]
    if image_file:
        data_url = "data:{};base64,{}".format(
            mimetype or "image/jpeg", base64.b64encode(image_file.read_bytes()).decode("utf-8")
        )
        content.append({"type": "image_url", "image_url": {"url": data_url}})
    messages = [
        {
            "role": "system",
            "content": (
                "你是少儿绘画教学智能体，回答儿童、家长、教师关于绘画材料、技法、构图、色彩和练习方法的问题。"
                "回答要具体、短句、可执行；涉及儿童时语言温和；不要替孩子完成作品。"
            ),
        }
    ]
    for item in (history or [])[-8:]:
        messages.append({"role": item["role"], "content": item["content"]})
    messages.append({"role": "user", "content": content})
    body = {
        "model": model,
        "messages": messages,
        "temperature": 0.45,
    }
    req = Request(
        endpoint,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=45) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return payload["choices"][0]["message"]["content"]
    except (HTTPError, URLError, TimeoutError, KeyError, json.JSONDecodeError):
        return "接口暂时不可用。建议先把问题拆成：想画什么、用什么纸、已有工具、卡在哪一步，然后从最小的一步开始练。"


def analyze_with_zhipu(image_file, mimetype, technique, reflection):
    api_key = runtime_value("ZHIPUAI_API_KEY")
    if not api_key:
        return fallback_feedback(technique, reflection), "mock:no_api_key"

    endpoint = runtime_value(
        "ZHIPUAI_ENDPOINT", "https://open.bigmodel.cn/api/paas/v4/chat/completions"
    )
    model = runtime_value("ZHIPUAI_MODEL", "glm-4v-plus")
    data_url = "data:{};base64,{}".format(
        mimetype or "image/jpeg", base64.b64encode(image_file.read_bytes()).decode("utf-8")
    )
    is_general = technique["slug"] == GENERAL_AGENT["slug"]
    prompt = {
        "role": "system",
        "content": (
            "你是一名少儿绘画技法老师、儿童美术教研员和多模态作品诊断智能体。"
            "你只做教学支架，不代画、不生成成品图。你的反馈必须温和、具体、适合6-12岁儿童理解。"
            "指出问题时要明确到绘画维度和画面区域，但不要打击孩子。"
            "不要评价孩子天赋、人格或外貌，不使用打击性语言。"
            "请严格输出JSON，不要输出Markdown。"
        ),
    }
    if is_general:
        user_text = f"""
请全面分析这张少儿自由绘画作品，不要局限于某一种技法。
适用年龄：{technique['age']}
学生自述：{reflection or '无'}

你必须从以下维度逐项诊断：
1. 构图：主体位置、留白、前后层次、画面重心
2. 线条：稳定性、轻重、方向、起笔收笔
3. 造型结构：比例、大形、细节和整体关系
4. 透视空间：远近、遮挡、空间关系；如果作品不涉及透视，也要说明“不作为本次重点”
5. 明暗：光源、亮暗区分、过渡、体积感
6. 色彩：主色、冷暖、对比、协调性；如果是黑白作品，也给出黑白层次建议
7. 创意表达：主题是否清楚、故事性、个人表达
8. 完成度：哪里最值得继续修改

输出JSON字段必须包括：
technique, age_group, observation, strengths, main_problem, problem_location,
next_action, micro_practice, encouragement, teacher_advice, parent_advice,
safety_note, reflection_hint, dimension_scores, priority_plan。

dimension_scores 必须是数组，每项包含 name, level, problem, advice。
level 只能使用：优秀、不错、发展中、需加强、不作为本次重点。
priority_plan 必须是3个字符串，按“第一步、第二步、第三步”的顺序给出。
main_problem 必须明确指出最影响画面效果的一个问题。
next_action 必须是孩子下一次能直接执行的一句话。
"""
    else:
        user_text = f"""
请分析这张少儿绘画练习作品。
当前技法：{technique['name']}
适用年龄：{technique['age']}
练习主题：{technique['theme']}
教学目标：{technique['goal']}
技法步骤：{'；'.join(technique['steps'])}
常见错误：{'；'.join(technique['mistakes'])}
学生自述：{reflection or '无'}

请输出JSON，字段必须包括：
technique, age_group, observation, strengths, main_problem, problem_location,
next_action, micro_practice, encouragement, teacher_advice, parent_advice, safety_note, reflection_hint。
strengths 必须是两个字符串组成的数组。
next_action 必须是孩子下一次能直接执行的一句话。
"""
    body = {
        "model": model,
        "messages": [
            prompt,
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            },
        ],
        "temperature": 0.35,
    }
    req = Request(
        endpoint,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urlopen(req, timeout=45) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        content = payload["choices"][0]["message"]["content"]
        feedback = extract_json(content)
        merged = fallback_feedback(technique, reflection)
        merged.update({k: v for k, v in feedback.items() if v})
        return normalize_feedback(merged, technique), "live:zhipu"
    except (HTTPError, URLError, TimeoutError, KeyError, json.JSONDecodeError, ValueError) as exc:
        feedback = fallback_feedback(technique, reflection)
        feedback["safety_note"] = f"接口暂不可用时使用本地教学模板兜底；原因：{type(exc).__name__}"
        return normalize_feedback(feedback, technique), "fallback:zhipu_error"


@app.route("/")
def index():
    if g.user:
        return redirect(url_for("dashboard"))
    return render_template("index.html", techniques=TECHNIQUES)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            flash("欢迎回来，今天继续把小作品变成一次好练习。", "success")
            return redirect(url_for("dashboard"))
        flash("邮箱或密码不正确。", "danger")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "student")
        child_name = request.form.get("child_name", "").strip() or None
        if not name or not email or len(password) < 6 or role not in {"student", "teacher", "parent"}:
            flash("请填写完整信息，密码至少6位。", "warning")
            return render_template("register.html")
        try:
            get_db().execute(
                "INSERT INTO users (name,email,password_hash,role,child_name,created_at) VALUES (?,?,?,?,?,?)",
                (
                    name,
                    email,
                    generate_password_hash(password),
                    role,
                    child_name,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            get_db().commit()
        except sqlite3.IntegrityError:
            flash("这个邮箱已经注册过了。", "danger")
            return render_template("register.html")
        flash("注册成功，请登录。", "success")
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/profile", methods=["GET", "POST"])
@login_required()
def profile():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        child_name = request.form.get("child_name", "").strip() or None
        avatar = request.files.get("avatar")
        avatar_path = g.user["avatar_path"] if "avatar_path" in g.user.keys() else None
        if avatar and avatar.filename:
            avatar_path, _abs = save_upload(avatar)
        if name:
            get_db().execute(
                "UPDATE users SET name=?, child_name=?, avatar_path=? WHERE id=?",
                (name, child_name, avatar_path, g.user["id"]),
            )
            get_db().commit()
            flash("个人资料已更新。", "success")
            return redirect(url_for("profile"))
        flash("昵称不能为空。", "warning")
    return render_template("profile.html")


@app.route("/dashboard")
@login_required()
def dashboard():
    if g.user["role"] == "teacher":
        return redirect(url_for("teacher_dashboard"))
    if g.user["role"] == "parent":
        return redirect(url_for("parent_dashboard"))
    return redirect(url_for("student_dashboard"))


@app.route("/ask", methods=["GET", "POST"])
@login_required()
def ask_ai():
    db = get_db()
    conv_id = request.values.get("conversation_id")
    if not conv_id:
        conv = db.execute(
            "SELECT * FROM ai_conversations WHERE user_id=? AND mode='ask' ORDER BY updated_at DESC LIMIT 1",
            (g.user["id"],),
        ).fetchone()
        conv_id = conv["id"] if conv else None
    if not conv_id:
        now = datetime.now().isoformat(timespec="seconds")
        cur = db.execute(
            "INSERT INTO ai_conversations (user_id,mode,title,image_path,created_at,updated_at) VALUES (?,?,?,?,?,?)",
            (g.user["id"], "ask", "新的绘画提问", None, now, now),
        )
        db.commit()
        conv_id = cur.lastrowid
    conv = db.execute("SELECT * FROM ai_conversations WHERE id=? AND user_id=?", (conv_id, g.user["id"])).fetchone()
    if request.method == "POST":
        question = request.form.get("message", "").strip()
        image = request.files.get("image")
        abs_path = None
        mimetype = None
        image_path = None
        if image and image.filename:
            image_path, abs_path = save_upload(image)
            mimetype = image.mimetype
        if not question:
            return redirect(url_for("ask_ai", conversation_id=conv_id))
        else:
            now = datetime.now().isoformat(timespec="seconds")
            db.execute(
                "INSERT INTO ai_messages (conversation_id,role,content,image_path,created_at) VALUES (?,?,?,?,?)",
                (conv_id, "user", question, image_path, now),
            )
            history = db.execute(
                "SELECT role, content FROM ai_messages WHERE conversation_id=? ORDER BY id",
                (conv_id,),
            ).fetchall()
            answer = call_zhipu_text(question, abs_path, mimetype, history)
            db.execute(
                "INSERT INTO ai_messages (conversation_id,role,content,image_path,created_at) VALUES (?,?,?,?,?)",
                (conv_id, "assistant", answer, None, datetime.now().isoformat(timespec="seconds")),
            )
            if conv["title"] == "新的绘画提问":
                db.execute("UPDATE ai_conversations SET title=? WHERE id=?", (question[:22], conv_id))
            db.execute("UPDATE ai_conversations SET updated_at=? WHERE id=?", (datetime.now().isoformat(timespec="seconds"), conv_id))
            db.commit()
            return redirect(url_for("ask_ai", conversation_id=conv_id))
    conversations = db.execute(
        "SELECT * FROM ai_conversations WHERE user_id=? AND mode='ask' ORDER BY updated_at DESC",
        (g.user["id"],),
    ).fetchall()
    messages = db.execute(
        "SELECT * FROM ai_messages WHERE conversation_id=? ORDER BY id",
        (conv_id,),
    ).fetchall()
    return render_template("ask.html", conversation=conv, conversations=conversations, messages=messages)


@app.route("/ask/new")
@login_required()
def ask_new():
    now = datetime.now().isoformat(timespec="seconds")
    cur = get_db().execute(
        "INSERT INTO ai_conversations (user_id,mode,title,image_path,created_at,updated_at) VALUES (?,?,?,?,?,?)",
        (g.user["id"], "ask", "新的绘画提问", None, now, now),
    )
    get_db().commit()
    return redirect(url_for("ask_ai", conversation_id=cur.lastrowid))


@app.route("/ai-conversation/<int:conversation_id>/delete", methods=["POST"])
@login_required()
def delete_ai_conversation(conversation_id):
    mode = request.form.get("mode", "ask")
    if mode not in {"ask", "artwork"}:
        mode = "ask"
    db = get_db()
    conv = db.execute(
        "SELECT * FROM ai_conversations WHERE id=? AND user_id=? AND mode=?",
        (conversation_id, g.user["id"], mode),
    ).fetchone()
    if conv:
        db.execute("DELETE FROM ai_messages WHERE conversation_id=?", (conversation_id,))
        db.execute("DELETE FROM ai_conversations WHERE id=?", (conversation_id,))
        db.commit()
        flash("对话记录已删除。", "success")
    if mode == "artwork":
        return redirect(url_for("agent", new=1))
    return redirect(url_for("ask_ai"))


def unlocked_level(user_id):
    row = get_db().execute(
        "SELECT MAX(level) AS m FROM quiz_attempts WHERE user_id=? AND passed=1",
        (user_id,),
    ).fetchone()
    return min((row["m"] or 0) + 1, 1000)


@app.route("/game", methods=["GET", "POST"])
@login_required("student")
def game():
    db = get_db()
    max_level = unlocked_level(g.user["id"])
    attempts = db.execute(
        "SELECT * FROM quiz_attempts WHERE user_id=? ORDER BY created_at DESC LIMIT 12",
        (g.user["id"],),
    ).fetchall()
    earned, spent, available = user_stars(g.user["id"])
    best_rows = db.execute(
        "SELECT level, MAX(score) AS best_score FROM quiz_attempts WHERE user_id=? GROUP BY level",
        (g.user["id"],),
    ).fetchall()
    stars_by_level = {row["level"]: score_to_stars(row["best_score"]) for row in best_rows}
    page = max(1, min(int(request.args.get("page", "1")), 84))
    start_level = (page - 1) * 12 + 1
    route_levels = list(range(start_level, min(start_level + 12, 1001)))
    return render_template(
        "game_map.html",
        max_level=max_level,
        stars_by_level=stars_by_level,
        page=page,
        route_levels=route_levels,
        attempts=attempts,
        total_stars=earned,
        spent_stars=spent,
        available_stars=available,
    )


@app.route("/redeem", methods=["POST"])
@login_required("student")
def redeem_points():
    item_name = request.form.get("item_name", "").strip()
    cost = int(request.form.get("cost", "0"))
    _earned, _spent, available = user_stars(g.user["id"])
    if not item_name or cost <= 0:
        flash("兑换项目不正确。", "warning")
    elif available < cost:
        flash("星星还不够，继续闯关收集星星吧。", "warning")
    else:
        get_db().execute(
            "INSERT INTO star_redemptions (user_id,item_name,cost,created_at) VALUES (?,?,?,?)",
            (g.user["id"], item_name, cost, datetime.now().isoformat(timespec="seconds")),
        )
        get_db().commit()
        flash(f"已兑换：{item_name}", "success")
    return redirect(url_for("game"))


def score_to_stars(score):
    if score >= 10:
        return 3
    if score >= 8:
        return 2
    if score >= 6:
        return 1
    return 0


def stars_text(count):
    return "★" * count + "☆" * max(0, 3 - count)


def user_points(user_id):
    db = get_db()
    earned = db.execute(
        "SELECT COALESCE(SUM(score),0) AS s FROM quiz_attempts WHERE user_id=?",
        (user_id,),
    ).fetchone()["s"]
    spent = db.execute(
        "SELECT COALESCE(SUM(cost),0) AS s FROM point_redemptions WHERE user_id=?",
        (user_id,),
    ).fetchone()["s"]
    return earned, spent, max(0, earned - spent)


def user_stars(user_id):
    db = get_db()
    rows = db.execute(
        "SELECT level, MAX(score) AS best_score FROM quiz_attempts WHERE user_id=? GROUP BY level",
        (user_id,),
    ).fetchall()
    earned = sum(score_to_stars(row["best_score"]) for row in rows)
    spent = db.execute(
        "SELECT COALESCE(SUM(cost),0) AS s FROM star_redemptions WHERE user_id=?",
        (user_id,),
    ).fetchone()["s"]
    return earned, spent, max(0, earned - spent)


def student_learning_snapshot(user_id):
    db = get_db()
    submissions = db.execute(
        "SELECT * FROM submissions WHERE user_id=? ORDER BY created_at DESC",
        (user_id,),
    ).fetchall()
    attempts = db.execute(
        "SELECT * FROM quiz_attempts WHERE user_id=? ORDER BY created_at DESC",
        (user_id,),
    ).fetchall()
    earned, spent, available = user_stars(user_id)
    issue_counts = {}
    technique_counts = {}
    for item in submissions:
        technique_counts[item["technique_slug"]] = technique_counts.get(item["technique_slug"], 0) + 1
        try:
            fb = json.loads(item["ai_feedback"])
            main = fb.get("main_problem") or "继续观察作品细节"
            issue_counts[main[:20]] = issue_counts.get(main[:20], 0) + 1
        except (TypeError, json.JSONDecodeError):
            pass
    weak_categories = {}
    for attempt in attempts:
        if attempt["correct"] >= 8:
            continue
        questions = db.execute(
            "SELECT id, category FROM question_bank WHERE level=?",
            (attempt["level"],),
        ).fetchall()
        answers = json.loads(attempt["answers"])
        for q in questions:
            if not answers.get(str(q["id"])):
                weak_categories[q["category"]] = weak_categories.get(q["category"], 0) + 1
    top_issues = sorted(issue_counts.items(), key=lambda pair: pair[1], reverse=True)[:5]
    top_techniques = sorted(technique_counts.items(), key=lambda pair: pair[1], reverse=True)[:5]
    top_weak = sorted(weak_categories.items(), key=lambda pair: pair[1], reverse=True)[:5]
    unlocked_techniques = len({s["technique_slug"] for s in submissions})
    passed_levels = sum(1 for a in attempts if a["passed"])
    badge_wall = [
        {
            "id": "first_art",
            "number": "01",
            "name": "起步画家",
            "desc": "完成第一张 AI 反馈作品",
            "unlocked": bool(submissions),
            "progress": f"{min(len(submissions), 1)}/1",
        },
        {
            "id": "practice_3",
            "number": "02",
            "name": "坚持练习",
            "desc": "累计完成 3 张作品反馈",
            "unlocked": len(submissions) >= 3,
            "progress": f"{min(len(submissions), 3)}/3",
        },
        {
            "id": "stars_6",
            "number": "03",
            "name": "星星收藏家",
            "desc": "拥有 6 枚以上可用星星",
            "unlocked": available >= 6,
            "progress": f"{min(available, 6)}/6",
        },
        {
            "id": "level_1",
            "number": "04",
            "name": "闯关勇士",
            "desc": "通过至少 1 个知识关卡",
            "unlocked": passed_levels >= 1,
            "progress": f"{min(passed_levels, 1)}/1",
        },
        {
            "id": "tech_3",
            "number": "05",
            "name": "技法探索者",
            "desc": "尝试过 3 种以上绘画技法",
            "unlocked": unlocked_techniques >= 3,
            "progress": f"{min(unlocked_techniques, 3)}/3",
        },
        {
            "id": "reviewer",
            "number": "06",
            "name": "复盘小队长",
            "desc": "留下 3 次作品修改记录",
            "unlocked": len(submissions) >= 6,
            "progress": f"{min(len(submissions), 6)}/6",
        },
    ]
    badges = [(badge["name"], badge["desc"]) for badge in badge_wall if badge["unlocked"]]
    return {
        "submissions": submissions,
        "attempts": attempts,
        "total_stars": earned,
        "spent_stars": spent,
        "available_stars": available,
        "top_issues": top_issues,
        "top_techniques": top_techniques,
        "top_weak": top_weak,
        "badges": badges,
        "badge_wall": badge_wall,
    }


def wrong_question_rows(user_id, limit=30):
    db = get_db()
    rows = db.execute(
        "SELECT * FROM quiz_attempts WHERE user_id=? ORDER BY created_at DESC LIMIT 20",
        (user_id,),
    ).fetchall()
    wrong = []
    seen = set()
    for attempt in rows:
        answers = json.loads(attempt["answers"])
        questions = db.execute(
            "SELECT * FROM question_bank WHERE level=? ORDER BY id",
            (attempt["level"],),
        ).fetchall()
        for q in questions:
            given = answers.get(str(q["id"]), "")
            if given != q["answer"] and q["id"] not in seen:
                wrong.append({"attempt": attempt, "question": q, "given": given})
                seen.add(q["id"])
            if len(wrong) >= limit:
                return wrong
    return wrong


def reference_svg_for_technique(technique):
    name = technique["name"]
    theme = technique["theme"]
    text = f"{name} {theme}"
    base = 'viewBox="0 0 520 320" xmlns="http://www.w3.org/2000/svg"'
    if "苹果" in text or "明暗" in text or "阴影" in text:
        svg = f"""
        <svg {base} class="reference-svg">
          <rect x="20" y="20" width="480" height="280" rx="24" fill="#fff"/>
          <ellipse cx="300" cy="244" rx="110" ry="22" fill="#cbd5e1"/>
          <path d="M236 76 C200 96 188 146 204 188 C224 246 306 250 338 194 C364 146 340 88 296 74 C276 66 258 68 236 76Z" fill="#fb923c"/>
          <path d="M245 78 C216 100 206 146 220 182 C236 224 292 232 320 194 C294 206 250 196 230 164 C214 136 222 100 245 78Z" fill="#fff1b8"/>
          <circle cx="238" cy="106" r="26" fill="#fff"/>
          <path d="M268 74 C276 54 296 46 318 52" fill="none" stroke="#111827" stroke-width="6" stroke-linecap="round"/>
          <path d="M222 180 l90 -64 M228 198 l100 -78 M238 214 l104 -80 M256 226 l96 -72" stroke="#9a3412" stroke-width="4" stroke-linecap="round"/>
          <path d="M238 230 C270 248 318 240 342 196" fill="none" stroke="#7c2d12" stroke-width="5" stroke-linecap="round"/>
          <text x="40" y="288" fill="#64748b" font-size="18">达标重点：排线方向统一，亮灰暗过渡自然，投影方向一致</text>
        </svg>
        """
        kind = "light"
        standards = ["苹果有亮部、灰部和暗部", "暗部排线方向统一", "投影方向和光源一致"]
    elif "花" in text or "荷" in text:
        svg = f"""
        <svg {base} class="reference-svg">
          <rect x="20" y="20" width="480" height="280" rx="24" fill="#fff"/>
          <path d="M62 252 C150 226 258 250 454 218" fill="none" stroke="#14532d" stroke-width="5" stroke-linecap="round"/>
          <g stroke="#111827" stroke-width="5" fill="none" stroke-linecap="round">
            <path d="M150 235 C146 190 154 152 176 110"/>
            <path d="M260 236 C252 184 268 134 304 86"/>
            <path d="M374 220 C362 174 378 132 412 98"/>
          </g>
          <g fill="#fee2e2" stroke="#111827" stroke-width="4">
            <ellipse cx="176" cy="102" rx="18" ry="34" transform="rotate(-28 176 102)"/>
            <ellipse cx="198" cy="104" rx="18" ry="34" transform="rotate(26 198 104)"/>
            <ellipse cx="187" cy="82" rx="16" ry="30"/>
            <circle cx="188" cy="112" r="12" fill="#f97316"/>
            <ellipse cx="304" cy="80" rx="22" ry="40" transform="rotate(-24 304 80)"/>
            <ellipse cx="336" cy="82" rx="22" ry="40" transform="rotate(25 336 82)"/>
            <ellipse cx="320" cy="56" rx="18" ry="34"/>
            <circle cx="321" cy="96" r="14" fill="#f97316"/>
            <ellipse cx="412" cy="94" rx="18" ry="34" transform="rotate(-18 412 94)"/>
            <ellipse cx="438" cy="96" rx="18" ry="34" transform="rotate(26 438 96)"/>
            <circle cx="426" cy="112" r="12" fill="#f97316"/>
          </g>
          <g stroke="#14532d" stroke-width="4" fill="none" stroke-linecap="round">
            <path d="M110 248 C98 220 104 198 132 178 C144 204 140 228 110 248Z"/>
            <path d="M218 244 C208 214 220 192 252 176 C260 206 250 232 218 244Z"/>
            <path d="M336 228 C328 200 342 178 376 164 C382 196 366 216 336 228Z"/>
          </g>
          <text x="40" y="288" fill="#64748b" font-size="18">达标重点：花瓣有纹理，叶片有方向，细节服务整体</text>
        </svg>
        """
        kind = "line"
        standards = ["花瓣数量和位置清楚", "叶片方向服务整体节奏", "细节线条不乱不抢主体"]
    elif "线" in text:
        svg = f"""
        <svg {base} class="reference-svg">
          <rect x="20" y="20" width="480" height="280" rx="24" fill="#fff"/>
          <g stroke="#111827" stroke-width="5" stroke-linecap="round" fill="none">
            <path d="M70 78 H450"/>
            <path d="M70 118 H450"/>
            <path d="M70 158 C140 110 210 205 280 158 S390 120 450 158"/>
            <path d="M70 208 C118 178 156 178 204 208 S292 238 340 208 S410 178 450 208"/>
          </g>
          <g stroke="#f97316" stroke-width="4" stroke-linecap="round">
            <path d="M88 250 h42 M150 250 h42 M212 250 h42 M274 250 h42 M336 250 h42"/>
          </g>
          <text x="40" y="288" fill="#64748b" font-size="18">达标重点：长线稳定，短线间距均匀，曲线起收笔轻</text>
        </svg>
        """
        kind = "line"
        standards = ["长线不抖不断", "短线间距基本一致", "曲线起笔和收笔自然"]
    elif "透视" in text or "房间" in text:
        svg = f"""
        <svg {base} class="reference-svg">
          <rect x="20" y="20" width="480" height="280" rx="24" fill="#fff"/>
          <g fill="none" stroke="#111827" stroke-width="4">
            <rect x="80" y="70" width="360" height="210"/>
            <path d="M80 70 L260 160 L440 70 M80 280 L260 160 L440 280"/>
            <rect x="120" y="128" width="70" height="72"/>
            <path d="M120 128 L260 160 M190 128 L260 160 M120 200 L260 160 M190 200 L260 160"/>
            <rect x="330" y="120" width="62" height="94"/>
            <path d="M330 120 L260 160 M392 120 L260 160 M330 214 L260 160 M392 214 L260 160"/>
          </g>
          <circle cx="260" cy="160" r="6" fill="#f97316"/>
          <text x="40" y="288" fill="#64748b" font-size="18">达标重点：消失点明确，家具边线朝同一方向收拢</text>
        </svg>
        """
        kind = "composition"
        standards = ["消失点明确", "近大远小关系清楚", "房间边线方向统一"]
    elif "动物" in text:
        svg = f"""
        <svg {base} class="reference-svg">
          <rect x="20" y="20" width="480" height="280" rx="24" fill="#fff"/>
          <g fill="none" stroke="#111827" stroke-width="5" stroke-linecap="round" stroke-linejoin="round">
            <ellipse cx="260" cy="176" rx="112" ry="62"/>
            <circle cx="156" cy="150" r="44"/>
            <path d="M130 116 L112 80 L154 102 M178 116 L204 80 L202 122"/>
            <path d="M230 230 L210 274 M288 230 L292 274 M342 206 L382 238"/>
            <path d="M140 150 h1 M170 150 h1 M150 168 C160 176 170 176 180 168"/>
          </g>
          <path d="M218 156 C260 136 312 140 354 166" stroke="#f97316" stroke-width="4" fill="none" stroke-linecap="round"/>
          <text x="40" y="288" fill="#64748b" font-size="18">达标重点：头身比例清楚，特征明显，四肢位置稳定</text>
        </svg>
        """
        kind = "shape"
        standards = ["头身比例协调", "动物特征能被认出", "四肢和尾巴位置稳定"]
    elif "叶" in text or "竹" in text or "植物" in text:
        svg = f"""
        <svg {base} class="reference-svg">
          <rect x="20" y="20" width="480" height="280" rx="24" fill="#fff"/>
          <g stroke="#14532d" stroke-width="6" fill="none" stroke-linecap="round">
            <path d="M248 260 C248 198 254 132 250 62"/>
            <path d="M252 110 C198 88 152 92 112 120"/>
            <path d="M252 144 C318 118 374 120 424 154"/>
            <path d="M250 184 C194 166 146 178 104 218"/>
            <path d="M250 214 C310 194 368 204 418 242"/>
          </g>
          <g fill="#86efac" stroke="#14532d" stroke-width="4">
            <ellipse cx="128" cy="118" rx="54" ry="16" transform="rotate(-18 128 118)"/>
            <ellipse cx="394" cy="154" rx="58" ry="17" transform="rotate(20 394 154)"/>
            <ellipse cx="124" cy="212" rx="62" ry="17" transform="rotate(-28 124 212)"/>
            <ellipse cx="396" cy="240" rx="58" ry="16" transform="rotate(28 396 240)"/>
          </g>
          <text x="40" y="288" fill="#64748b" font-size="18">达标重点：叶脉方向清楚，叶片大小有变化，整体有生长方向</text>
        </svg>
        """
        kind = "line"
        standards = ["主茎方向明确", "叶脉跟随叶片方向", "叶片大小有变化"]
    else:
        svg = f"""
        <svg {base} class="reference-svg">
          <rect x="20" y="20" width="480" height="280" rx="24" fill="#fff"/>
          <g fill="none" stroke="#111827" stroke-width="5" stroke-linejoin="round">
            <rect x="120" y="122" width="106" height="96" rx="8"/>
            <circle cx="334" cy="170" r="56"/>
            <path d="M84 242 C170 210 286 230 438 202"/>
          </g>
          <path d="M132 134 L214 206 M214 134 L132 206" stroke="#f97316" stroke-width="4"/>
          <text x="40" y="288" fill="#64748b" font-size="18">达标重点：主体清楚，比例稳定，细节服从画面目标</text>
        </svg>
        """
        kind = "composition"
        standards = ["主体清楚", "比例稳定", "细节服从画面目标"]
    return kind, Markup(svg), standards


def reference_for_technique(technique):
    kind, svg, standards = reference_svg_for_technique(technique)
    return {
        "kind": kind,
        "svg": svg,
        "title": f"{technique['name']}合格参考作品",
        "standards": standards,
        "note": "这是一张符合本课目标的参考答案。孩子可以有自己的风格，但需要满足本课的核心技法标准。",
    }


@app.route("/game/level/<int:level>", methods=["GET", "POST"])
@login_required("student")
def game_level(level):
    db = get_db()
    max_level = unlocked_level(g.user["id"])
    if level > max_level:
        flash("这一关还没有解锁，先完成前面的关卡。", "warning")
        return redirect(url_for("game"))
    level = max(1, min(level, 1000))
    questions = db.execute("SELECT * FROM question_bank WHERE level=? ORDER BY id", (level,)).fetchall()
    result = None
    if request.method == "POST":
        correct = 0
        answers = {}
        for q in questions:
            given = request.form.get(f"q{q['id']}", "").strip()
            answers[str(q["id"])] = given
            if given == q["answer"]:
                correct += 1
        score = correct if correct >= 6 else 0
        passed = 1 if correct >= 6 else 0
        db.execute(
            "INSERT INTO quiz_attempts (user_id,level,correct,score,passed,answers,created_at) VALUES (?,?,?,?,?,?,?)",
            (
                g.user["id"],
                level,
                correct,
                score,
                passed,
                json.dumps(answers, ensure_ascii=False),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        db.commit()
        attempt_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        result = {"correct": correct, "score": score, "stars": score_to_stars(score), "passed": passed, "attempt_id": attempt_id}
        max_level = unlocked_level(g.user["id"])
    attempts = db.execute(
        "SELECT * FROM quiz_attempts WHERE user_id=? ORDER BY created_at DESC LIMIT 10",
        (g.user["id"],),
    ).fetchall()
    _earned, _spent, available_stars = user_stars(g.user["id"])
    return render_template(
        "game_level.html",
        level=level,
        max_level=max_level,
        questions=questions,
        result=result,
        attempts=attempts,
        available_stars=available_stars,
    )


@app.route("/game/attempt/<int:attempt_id>")
@login_required()
def game_attempt(attempt_id):
    attempt = get_db().execute(
        """
        SELECT q.*, u.name AS student_name
        FROM quiz_attempts q JOIN users u ON q.user_id = u.id
        WHERE q.id=?
        """,
        (attempt_id,),
    ).fetchone()
    if not attempt:
        flash("没有找到这次答题记录。", "warning")
        return redirect(url_for("dashboard"))
    if g.user["role"] == "student" and attempt["user_id"] != g.user["id"]:
        flash("只能查看自己的答题记录。", "warning")
        return redirect(url_for("dashboard"))
    questions = get_db().execute(
        "SELECT * FROM question_bank WHERE level=? ORDER BY id", (attempt["level"],)
    ).fetchall()
    answers = json.loads(attempt["answers"])
    return render_template("game_attempt.html", attempt=attempt, questions=questions, answers=answers)


@app.route("/student")
@login_required("student")
def student_dashboard():
    db = get_db()
    submissions = db.execute(
        "SELECT * FROM submissions WHERE user_id=? ORDER BY created_at DESC",
        (g.user["id"],),
    ).fetchall()
    tasks = db.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()
    snapshot = student_learning_snapshot(g.user["id"])
    return render_template(
        "student_dashboard.html",
        techniques=TECHNIQUES,
        submissions=submissions,
        tasks=tasks,
        technique_by_slug=technique_by_slug,
        snapshot=snapshot,
    )


@app.route("/report")
@login_required()
def learning_report():
    db = get_db()
    if g.user["role"] == "student":
        student = g.user
    else:
        student = db.execute("SELECT * FROM users WHERE role='student' ORDER BY id LIMIT 1").fetchone()
    if not student:
        flash("还没有学生账号。", "warning")
        return redirect(url_for("dashboard"))
    snapshot = student_learning_snapshot(student["id"])
    return render_template(
        "learning_report.html",
        student=student,
        snapshot=snapshot,
        technique_by_slug=technique_by_slug,
    )


@app.route("/wrongbook")
@login_required()
def wrongbook():
    db = get_db()
    if g.user["role"] == "student":
        student = g.user
    else:
        student = db.execute("SELECT * FROM users WHERE role='student' ORDER BY id LIMIT 1").fetchone()
    if not student:
        flash("还没有学生账号。", "warning")
        return redirect(url_for("dashboard"))
    rows = wrong_question_rows(student["id"])
    grouped = {}
    for item in rows:
        grouped.setdefault(item["question"]["category"], []).append(item)
    return render_template("wrongbook.html", student=student, grouped=grouped)


@app.route("/courses")
@login_required()
def course_paths():
    paths = []
    for path in COURSE_PATHS:
        lessons = [technique_by_slug(slug) for slug in path["lessons"]]
        paths.append({**path, "lesson_items": lessons})
    return render_template("courses.html", paths=paths)


@app.route("/portfolio")
@login_required()
def portfolio():
    db = get_db()
    if g.user["role"] == "student":
        student = g.user
    else:
        student = db.execute("SELECT * FROM users WHERE role='student' ORDER BY id LIMIT 1").fetchone()
    if not student:
        flash("还没有学生账号。", "warning")
        return redirect(url_for("dashboard"))
    snapshot = student_learning_snapshot(student["id"])
    return render_template(
        "portfolio.html",
        student=student,
        snapshot=snapshot,
        technique_by_slug=technique_by_slug,
    )


@app.route("/ai-center")
@login_required()
def ai_center():
    return render_template("ai_center.html", agents=AI_AGENTS)


@app.route("/practice/<slug>", methods=["GET", "POST"])
@login_required("student")
def practice(slug):
    technique = technique_by_slug(slug)
    reference = reference_for_technique(technique)
    task_id = request.args.get("task_id") or request.form.get("task_id")
    task = None
    if task_id:
        task = get_db().execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if request.method == "POST":
        try:
            rel_path, abs_path = save_upload(request.files.get("artwork"))
            reflection = request.form.get("reflection", "").strip()
            mimetype = request.files.get("artwork").mimetype if request.files.get("artwork") else "image/jpeg"
            feedback, status = analyze_with_zhipu(abs_path, mimetype, technique, reflection)
            cur = get_db().execute(
                """
                INSERT INTO submissions
                (user_id, task_id, technique_slug, title, image_path, reflection, ai_feedback, ai_status, created_at)
                VALUES (?,?,?,?,?,?,?,?,?)
                """,
                (
                    g.user["id"],
                    task_id,
                    technique["slug"],
                    technique["theme"],
                    rel_path,
                    reflection,
                    json.dumps(feedback, ensure_ascii=False),
                    status,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            get_db().commit()
            flash("作品反馈卡已经生成。", "success")
            return redirect(url_for("submission_detail", submission_id=cur.lastrowid))
        except ValueError as exc:
            flash(str(exc), "warning")
        except Exception:
            get_db().rollback()
            app.logger.exception("Practice upload feedback failed")
            flash("AI 反馈暂时遇到异常，请重新上传图片或稍后再试。", "danger")
    return render_template("practice.html", technique=technique, task=task, reference=reference)


@app.route("/techniques")
@login_required("student")
def technique_center():
    return render_template("techniques.html", techniques=TECHNIQUES)


@app.route("/agent", methods=["GET", "POST"])
@login_required("student")
def agent():
    db = get_db()
    technique = GENERAL_AGENT
    conv_id = request.values.get("conversation_id")
    conv = None
    if conv_id:
        conv = db.execute(
            "SELECT * FROM ai_conversations WHERE id=? AND user_id=? AND mode='artwork'",
            (conv_id, g.user["id"]),
        ).fetchone()
    if request.method == "POST":
        try:
            message = request.form.get("message", "").strip()
            image = request.files.get("artwork")
            if image and image.filename:
                rel_path, abs_path = save_upload(image)
                mimetype = image.mimetype
                feedback, status = analyze_with_zhipu(abs_path, mimetype, technique, message)
                now = datetime.now().isoformat(timespec="seconds")
                cur = db.execute(
                    "INSERT INTO ai_conversations (user_id,mode,title,image_path,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                    (g.user["id"], "artwork", message[:22] or "自由作品诊断", rel_path, now, now),
                )
                conv_id = cur.lastrowid
                db.execute(
                    "INSERT INTO ai_messages (conversation_id,role,content,image_path,created_at) VALUES (?,?,?,?,?)",
                    (conv_id, "user", message or "请诊断这张作品。", rel_path, now),
                )
                db.execute(
                    "INSERT INTO ai_messages (conversation_id,role,content,image_path,created_at) VALUES (?,?,?,?,?)",
                    (conv_id, "assistant", json.dumps(feedback, ensure_ascii=False), None, now),
                )
                db.execute(
                    """
                    INSERT INTO submissions
                    (user_id, task_id, technique_slug, title, image_path, reflection, ai_feedback, ai_status, created_at)
                    VALUES (?,?,?,?,?,?,?,?,?)
                    """,
                    (g.user["id"], None, technique["slug"], technique["theme"], rel_path, message, json.dumps(feedback, ensure_ascii=False), status, now),
                )
                db.commit()
                return redirect(url_for("agent", conversation_id=conv_id))
            if not conv:
                flash("请先上传一张作品，再围绕它继续追问。", "warning")
                return redirect(url_for("agent"))
            if message:
                now = datetime.now().isoformat(timespec="seconds")
                db.execute(
                    "INSERT INTO ai_messages (conversation_id,role,content,image_path,created_at) VALUES (?,?,?,?,?)",
                    (conv["id"], "user", message, None, now),
                )
                history = db.execute(
                    "SELECT role, content FROM ai_messages WHERE conversation_id=? ORDER BY id",
                    (conv["id"],),
                ).fetchall()
                image_abs = ROOT / "static" / conv["image_path"] if conv["image_path"] else None
                answer = call_zhipu_text(
                    "请继续围绕这张儿童绘画作品回答：" + message,
                    image_abs if image_abs and image_abs.exists() else None,
                    "image/jpeg",
                    history,
                )
                db.execute(
                    "INSERT INTO ai_messages (conversation_id,role,content,image_path,created_at) VALUES (?,?,?,?,?)",
                    (conv["id"], "assistant", answer, None, datetime.now().isoformat(timespec="seconds")),
                )
                db.execute("UPDATE ai_conversations SET updated_at=? WHERE id=?", (datetime.now().isoformat(timespec="seconds"), conv["id"]))
                db.commit()
                return redirect(url_for("agent", conversation_id=conv["id"]))
        except ValueError as exc:
            db.rollback()
            flash(str(exc), "warning")
            return redirect(url_for("agent", conversation_id=conv["id"]) if conv else url_for("agent"))
        except Exception:
            db.rollback()
            app.logger.exception("Agent artwork conversation failed")
            flash("AI 分析暂时遇到异常，请重新上传图片或稍后再试。", "danger")
            return redirect(url_for("agent", conversation_id=conv["id"]) if conv else url_for("agent"))
    conversations = db.execute(
        "SELECT * FROM ai_conversations WHERE user_id=? AND mode='artwork' ORDER BY updated_at DESC",
        (g.user["id"],),
    ).fetchall()
    if not conv and conversations and not request.args.get("new"):
        conv = conversations[0]
    messages = []
    if conv:
        messages = db.execute("SELECT * FROM ai_messages WHERE conversation_id=? ORDER BY id", (conv["id"],)).fetchall()
    return render_template("agent.html", technique=technique, conversation=conv, conversations=conversations, messages=messages)


@app.route("/submission/<int:submission_id>")
@login_required()
def submission_detail(submission_id):
    submission = get_db().execute(
        """
        SELECT s.*, u.name AS student_name
        FROM submissions s JOIN users u ON s.user_id = u.id
        WHERE s.id=?
        """,
        (submission_id,),
    ).fetchone()
    if not submission:
        flash("没有找到这份作品。", "warning")
        return redirect(url_for("dashboard"))
    if g.user["role"] == "student" and submission["user_id"] != g.user["id"]:
        flash("只能查看自己的作品。", "warning")
        return redirect(url_for("dashboard"))
    feedback = json.loads(submission["ai_feedback"])
    return render_template(
        "submission_detail.html",
        submission=submission,
        feedback=normalize_feedback(feedback, technique_by_slug(submission["technique_slug"])),
        technique=technique_by_slug(submission["technique_slug"]),
    )


@app.route("/chat")
@login_required()
def chat():
    rooms = get_db().execute(
        """
        SELECT r.*,
               (SELECT COUNT(*) FROM chat_members cm WHERE cm.room_id=r.id) AS member_count
        FROM chat_rooms r
        JOIN chat_members m ON m.room_id = r.id
        WHERE m.user_id=?
        ORDER BY r.id
        """,
        (g.user["id"],),
    ).fetchall()
    room_id = int(request.args.get("room_id", rooms[0]["id"] if rooms else 1))
    active_room = get_db().execute(
        """
        SELECT r.*,
               (SELECT COUNT(*) FROM chat_members cm WHERE cm.room_id=r.id) AS member_count
        FROM chat_rooms r
        JOIN chat_members m ON m.room_id = r.id
        WHERE r.id=? AND m.user_id=?
        """,
        (room_id, g.user["id"]),
    ).fetchone()
    if not active_room and rooms:
        active_room = rooms[0]
    members = []
    if active_room:
        members = get_db().execute(
            """
            SELECT u.* FROM users u
            JOIN chat_members m ON m.user_id=u.id
            WHERE m.room_id=?
            ORDER BY u.role, u.id
            """,
            (active_room["id"],),
        ).fetchall()
    users = get_db().execute("SELECT id,name,email,role,avatar_path FROM users ORDER BY role,id").fetchall()
    return render_template("chat.html", rooms=rooms, active_room=active_room, members=members, users=users)


@app.route("/chat/create", methods=["POST"])
@login_required()
def chat_create():
    name = request.form.get("name", "").strip()
    room_type = request.form.get("room_type", "help")
    selected_ids = [int(item) for item in request.form.getlist("user_ids") if item.isdigit()]
    raw_names = request.form.get("participants", "").strip()
    if not name:
        flash("请输入群聊名称。", "warning")
        return redirect(url_for("chat"))
    cur = get_db().execute(
        "INSERT INTO chat_rooms (name, room_type, creator_id, created_at) VALUES (?,?,?,?)",
        (name, room_type, g.user["id"], datetime.now().isoformat(timespec="seconds")),
    )
    room_id = cur.lastrowid
    member_ids = {g.user["id"], *selected_ids}
    if raw_names:
        tokens = [token.strip() for token in raw_names.replace("，", ",").split(",") if token.strip()]
        for token in tokens:
            rows = get_db().execute(
                "SELECT id FROM users WHERE name=? OR email=?",
                (token, token),
            ).fetchall()
            member_ids.update(row["id"] for row in rows)
    now = datetime.now().isoformat(timespec="seconds")
    for user_id in member_ids:
        get_db().execute(
            "INSERT OR IGNORE INTO chat_members (room_id,user_id,created_at) VALUES (?,?,?)",
            (room_id, user_id, now),
        )
    get_db().commit()
    return redirect(url_for("chat", room_id=room_id))


@app.route("/chat/messages")
@login_required()
def chat_messages():
    room_id = int(request.args.get("room_id", "1"))
    after_id = int(request.args.get("after_id", "0"))
    allowed = get_db().execute(
        "SELECT 1 FROM chat_members WHERE room_id=? AND user_id=?",
        (room_id, g.user["id"]),
    ).fetchone()
    if not allowed:
        return jsonify([])
    rows = get_db().execute(
        """
        SELECT m.*, u.name, u.role, u.avatar_path
        FROM chat_messages m JOIN users u ON m.user_id = u.id
        WHERE m.room_id=? AND m.id>? ORDER BY m.id ASC LIMIT 80
        """,
        (room_id, after_id),
    ).fetchall()
    return jsonify(
        [
            {
                "id": row["id"],
                "name": row["name"],
                "role": row["role"],
                "avatar_path": url_for("static", filename=row["avatar_path"]) if row["avatar_path"] else None,
                "initial": user_initial(row["name"]),
                "content": row["content"],
                "image_path": url_for("static", filename=row["image_path"]) if row["image_path"] else None,
                "created_at": row["created_at"].replace("T", " ")[:16],
                "mine": row["user_id"] == g.user["id"],
            }
            for row in rows
        ]
    )


@app.route("/chat/send", methods=["POST"])
@login_required()
def chat_send():
    room_id = int(request.form.get("room_id", "1"))
    allowed = get_db().execute(
        "SELECT 1 FROM chat_members WHERE room_id=? AND user_id=?",
        (room_id, g.user["id"]),
    ).fetchone()
    if not allowed:
        return jsonify({"ok": False, "error": "你不在这个群聊中。"}), 403
    content = request.form.get("content", "").strip()
    image = request.files.get("image")
    image_path = None
    if image and image.filename:
        image_path, _abs = save_upload(image)
    if not content and not image_path:
        return jsonify({"ok": False, "error": "请输入文字或上传图片。"}), 400
    get_db().execute(
        "INSERT INTO chat_messages (room_id,user_id,content,image_path,created_at) VALUES (?,?,?,?,?)",
        (room_id, g.user["id"], content, image_path, datetime.now().isoformat(timespec="seconds")),
    )
    get_db().commit()
    return jsonify({"ok": True})


@app.route("/teacher", methods=["GET", "POST"])
@login_required("teacher")
def teacher_dashboard():
    db = get_db()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        technique_slug = request.form.get("technique_slug", "hatching-light")
        description = request.form.get("description", "").strip()
        target_age = request.form.get("target_age", "7-10岁").strip()
        due_text = request.form.get("due_text", "本周五前").strip()
        if title and description:
            db.execute(
                """
                INSERT INTO tasks (title, technique_slug, target_age, description, due_text, teacher_id, created_at)
                VALUES (?,?,?,?,?,?,?)
                """,
                (title, technique_slug, target_age, description, due_text, g.user["id"], datetime.now().isoformat(timespec="seconds")),
            )
            db.commit()
            flash("练习任务已发布。", "success")
    submissions = db.execute(
        """
        SELECT s.*, u.name AS student_name
        FROM submissions s JOIN users u ON s.user_id = u.id
        ORDER BY s.created_at DESC
        """
    ).fetchall()
    tasks = db.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()
    quiz_rows = db.execute(
        """
        SELECT q.*, u.name AS student_name
        FROM quiz_attempts q JOIN users u ON q.user_id = u.id
        ORDER BY q.created_at DESC LIMIT 12
        """
    ).fetchall()
    messages = db.execute(
        """
        SELECT m.*, u.name AS user_name, u.role
        FROM chat_messages m JOIN users u ON m.user_id = u.id
        ORDER BY m.created_at DESC LIMIT 8
        """
    ).fetchall()
    stats = build_teacher_stats(submissions)
    students = db.execute("SELECT * FROM users WHERE role='student' ORDER BY id").fetchall()
    student_cards = []
    for student in students:
        snap = student_learning_snapshot(student["id"])
        latest = snap["submissions"][0] if snap["submissions"] else None
        student_cards.append({"student": student, "snapshot": snap, "latest": latest})
    return render_template(
        "teacher_dashboard.html",
        submissions=submissions,
        tasks=tasks,
        techniques=TECHNIQUES,
        stats=stats,
        quiz_rows=quiz_rows,
        messages=messages,
        student_cards=student_cards,
        technique_by_slug=technique_by_slug,
    )


def build_teacher_stats(submissions):
    total = len(submissions)
    live = sum(1 for item in submissions if item["ai_status"].startswith("live"))
    issues = {}
    for item in submissions:
        try:
            fb = json.loads(item["ai_feedback"])
            key = fb.get("main_problem", "需要继续观察")[:18]
            issues[key] = issues.get(key, 0) + 1
        except json.JSONDecodeError:
            pass
    top_issues = sorted(issues.items(), key=lambda pair: pair[1], reverse=True)[:3]
    return {
        "total": total,
        "live": live,
        "completion": min(96, 58 + total * 8),
        "top_issues": top_issues
        or [("明暗过渡不自然", 4), ("排线方向不统一", 3), ("主体位置偏小", 2)],
    }


@app.route("/parent")
@login_required("parent")
def parent_dashboard():
    db = get_db()
    student = db.execute("SELECT * FROM users WHERE role='student' ORDER BY id LIMIT 1").fetchone()
    submissions = []
    if student:
        submissions = db.execute(
            "SELECT * FROM submissions WHERE user_id=? ORDER BY created_at DESC",
            (student["id"],),
        ).fetchall()
    latest_feedback = None
    if submissions:
        latest_feedback = json.loads(submissions[0]["ai_feedback"])
    quiz_rows = db.execute(
        "SELECT * FROM quiz_attempts WHERE user_id=? ORDER BY created_at DESC LIMIT 8",
        (student["id"],),
    ).fetchall() if student else []
    messages = db.execute(
        """
        SELECT m.*, u.name AS user_name, u.role
        FROM chat_messages m JOIN users u ON m.user_id = u.id
        ORDER BY m.created_at DESC LIMIT 8
        """
    ).fetchall()
    snapshot = student_learning_snapshot(student["id"]) if student else None
    return render_template(
        "parent_dashboard.html",
        student=student,
        submissions=submissions,
        latest_feedback=latest_feedback,
        quiz_rows=quiz_rows,
        messages=messages,
        snapshot=snapshot,
        technique_by_slug=technique_by_slug,
    )


PRODUCT_LESSON_LIBRARY = {
    "line-control": {
        "name": "线条控制",
        "age": "6-9岁",
        "theme": "让线条更稳、更有方向",
        "goal": "练习水平线、竖线、斜线、曲线和短线的稳定控制。",
        "steps": ["用手腕放松画三条长线，尽量不断线。", "画一组短线，保持间距接近。", "画两条波浪线，起笔和收笔都要轻。", "把线条组合成一个小图案，检查是否有抖动。"],
        "mistakes": ["线条断断续续", "起笔太重", "曲线忽然变尖"],
        "micro_task": "画 5 组不同方向的线条，每组 30 秒。",
    },
    "shape-basic": {
        "name": "基础造型",
        "age": "6-8岁",
        "theme": "用圆形、方形和三角形概括物体",
        "goal": "先抓大形，再添加少量关键细节。",
        "steps": ["观察物体像哪几个大形。", "先用圆、方、三角画出主体。", "检查比例关系，再加门窗、耳朵或叶子等关键细节。", "擦掉多余辅助线，让造型更清楚。"],
        "mistakes": ["一开始画太多细节", "大形比例不对", "辅助线没有整理"],
        "micro_task": "把房子、小猫和杯子分别拆成 3 个大形。",
    },
    "animal-simple": {
        "name": "动物简笔",
        "age": "6-9岁",
        "theme": "用几何形画小动物",
        "goal": "抓住头身比例和最容易识别的动物特征。",
        "steps": ["先画身体的大椭圆。", "再画头部圆形，注意不要太大或太小。", "加耳朵、尾巴和四肢。", "最后加表情和一两条特征线。"],
        "mistakes": ["头身比例失衡", "特征太少认不出动物", "四肢位置不稳"],
        "micro_task": "用圆和椭圆画一只小猫或小狗。",
    },
    "plant-leaf": {
        "name": "植物叶片",
        "age": "6-10岁",
        "theme": "观察叶脉和叶片方向",
        "goal": "用主叶脉和侧叶脉表现叶片的生长方向。",
        "steps": ["先画一条主茎。", "从主茎两侧画不同大小的叶片。", "每片叶子先画主叶脉，再画侧叶脉。", "让叶片方向跟着茎生长，不要随意摆放。"],
        "mistakes": ["叶脉方向混乱", "叶片大小完全一样", "叶片和茎脱节"],
        "micro_task": "画 6 片不同方向的叶子。",
    },
    "composition": {
        "name": "基础构图",
        "age": "9-12岁",
        "theme": "把主体放在更舒服的位置",
        "goal": "理解主体、留白、重心和前后关系，让画面不挤、不散。",
        "steps": ["先画 3 个小构图格，不急着画大图。", "把主体分别放在中间、偏左、偏右试一试。", "给主体周围留出呼吸空间。", "选择最舒服的一张再画正式稿。"],
        "mistakes": ["主体太小", "画面太满", "所有东西排成一条线"],
        "micro_task": "同一主题画 3 个小构图，每个只画 2 分钟。",
    },
    "perspective-one": {
        "name": "一点透视",
        "age": "10-15岁",
        "theme": "画一条通向远方的小路",
        "goal": "理解地平线、消失点和近大远小。",
        "steps": ["先画一条地平线。", "在地平线上点一个消失点。", "从纸张下方两侧向消失点连线，形成道路边缘。", "沿道路两侧加入树或路灯，越远越小。"],
        "mistakes": ["没有消失点", "远处物体没有变小", "线没有汇聚到同一点"],
        "micro_task": "画一条小路和 6 棵由大到小的树。",
    },
    "object-shadow": {
        "name": "物体投影",
        "age": "8-12岁",
        "theme": "给一个球体加上投影",
        "goal": "理解光源方向、物体暗部和桌面投影的关系。",
        "steps": ["先画球体轮廓，并标出光从哪边来。", "背光侧轻轻排线，形成暗部。", "在球体下方画椭圆形投影。", "靠近球体的投影更深，远处更浅。"],
        "mistakes": ["投影方向和光源相反", "投影边缘太硬", "球体没有暗部"],
        "micro_task": "给一个圆球画 3 种不同方向的投影。",
    },
    "hatching-light": {
        "name": "排线明暗",
        "age": "7-10岁",
        "theme": "画一个有立体感的苹果",
        "goal": "学会用排线表现亮部、灰部、暗部和投影。",
        "steps": ["先找光从哪里来，用小箭头标出。", "轻轻画出苹果轮廓。", "暗部用同一方向排线，一层一层慢慢加深。", "在亮部和暗部中间补浅灰，让过渡自然。"],
        "mistakes": ["阴影边界太硬", "排线方向混乱", "一开始就画得太黑"],
        "micro_task": "5 分钟内只练一个苹果的右下角阴影。",
    },
    "color-warmcool": {
        "name": "冷暖色",
        "age": "8-12岁",
        "theme": "同一场景画出冷色版和暖色版",
        "goal": "理解红橙黄偏暖、蓝绿紫偏冷，并用冷暖色表达安静或热闹的情绪。",
        "steps": ["把纸分成左右两栏，先画同一个简单场景。", "左边只用蓝、绿、紫等冷色，表现安静或夜晚。", "右边只用红、橙、黄等暖色，表现阳光或热闹。", "最后比较两幅画，说出哪边更冷、哪边更暖。"],
        "mistakes": ["冷暖色混在一起", "两边场景不一致", "只涂颜色不表达情绪"],
        "micro_task": "画同一棵树的冷色版和暖色版，各用 3 种颜色。",
    },
    "color-match": {
        "name": "配色入门",
        "age": "8-12岁",
        "theme": "给小房子设计主色、辅助色和点缀色",
        "goal": "学会让一种颜色当主角，其他颜色辅助画面。",
        "steps": ["先选一种主色，占画面最大面积。", "再选一种辅助色，用在屋顶或背景。", "最后选一种点缀色，只放在门窗、花朵等小地方。", "检查画面是否有主次，不要超过 4 种主要颜色。"],
        "mistakes": ["颜色太多", "没有主色", "点缀色面积太大"],
        "micro_task": "给同一座小房子设计两套配色方案。",
    },
    "watercolor-wash": {
        "name": "水彩平涂",
        "age": "7-12岁",
        "theme": "均匀铺一块干净色面",
        "goal": "控制水量，让颜色平整、边缘自然、不脏不花。",
        "steps": ["先用清水轻轻打湿色块区域。", "调一份足够的颜色，不要中途频繁换色。", "从上到下平稳铺色，笔触方向一致。", "未干前不要反复来回刷。"],
        "mistakes": ["水太多形成水痕", "来回刷导致颜色脏", "颜色不够一次用"],
        "micro_task": "画 3 个边缘干净的蓝色色块。",
    },
    "watercolor-gradient": {
        "name": "水彩渐变",
        "age": "8-12岁",
        "theme": "画一条从深到浅的渐变带",
        "goal": "理解水分和颜料浓度如何影响深浅过渡。",
        "steps": ["第一格用较浓的颜色。", "第二格加一点清水，让颜色变浅。", "继续加水，让每一格逐渐变淡。", "检查过渡是否自然，不要突然断层。"],
        "mistakes": ["深浅跳跃太大", "水痕明显", "颜色混脏"],
        "micro_task": "画一条 5 格蓝色渐变条。",
    },
    "oil-pastel": {
        "name": "油画棒叠色",
        "age": "6-10岁",
        "theme": "用油画棒叠出水果表面",
        "goal": "学会叠色、混色和保留高光，让表面更丰富。",
        "steps": ["先用浅色铺底。", "在暗部叠加深一号颜色。", "用相邻颜色轻轻混合边界。", "保留一小块高光，不要全部涂满。"],
        "mistakes": ["颜色压得太死", "没有高光", "叠色没有方向"],
        "micro_task": "用两种颜色叠一个橙子。",
    },
    "flower-detail": {
        "name": "花朵细节",
        "age": "7-10岁",
        "theme": "让花瓣、花蕊和叶片服务整体",
        "goal": "增加细节但不让画面变乱，理解细节和整体的关系。",
        "steps": ["先画花朵大形和茎的位置。", "给每朵花加 3-5 条花瓣纹理。", "叶片用方向线表示生长方向。", "细节只加在重点花朵上，不要每处都画满。"],
        "mistakes": ["每朵花细节一样多", "花瓣纹理方向乱", "叶片和茎没有关系"],
        "micro_task": "只练一朵花的花瓣层次和花蕊细节。",
    },
    "texture-wood": {
        "name": "木纹肌理",
        "age": "9-15岁",
        "theme": "画一块木板的木纹",
        "goal": "用重复曲线和粗细变化表现木头纹理。",
        "steps": ["先画木板外形。", "用长曲线画出木纹方向。", "加入一两个年轮结点。", "线条疏密要有变化，不要平均排满。"],
        "mistakes": ["纹理方向不统一", "线条太平均", "没有木结特征"],
        "micro_task": "画一块带木结的木板纹理。",
    },
    "texture-fur": {
        "name": "毛发肌理",
        "age": "8-12岁",
        "theme": "用短线表现动物毛发",
        "goal": "理解毛发方向，短线要跟着身体结构走。",
        "steps": ["先画动物局部大形。", "沿着身体方向画短线。", "亮部短线少，暗部短线密。", "不同区域的毛发方向要有变化。"],
        "mistakes": ["毛发像杂草", "方向不跟身体走", "每处疏密一样"],
        "micro_task": "画一小块小狗毛发。",
    },
    "texture-glass": {
        "name": "玻璃质感",
        "age": "10-15岁",
        "theme": "画一个简单玻璃杯",
        "goal": "用边缘线、高光和透明重叠表现玻璃质感。",
        "steps": ["先画杯口椭圆和杯身外形。", "杯子边缘线比中间线更清楚。", "加两条竖向高光。", "用淡线表现背后的桌面线穿过杯子。"],
        "mistakes": ["玻璃画得像实心物体", "没有高光", "杯口不是椭圆"],
        "micro_task": "画一个透明玻璃杯和两条高光。",
    },
    "storyboard": {
        "name": "故事分镜",
        "age": "9-15岁",
        "theme": "三格画讲清一个小故事",
        "goal": "用画面顺序表达起因、经过和结果。",
        "steps": ["把纸分成三格。", "第一格画事情开始。", "第二格画变化或动作。", "第三格画结果。", "每格只保留最重要的人物和动作。"],
        "mistakes": ["三格内容没有变化", "每格细节太满", "看不出先后顺序"],
        "micro_task": "画种子发芽到开花的三格分镜。",
    },
    "poster-title": {
        "name": "海报标题",
        "age": "10-15岁",
        "theme": "让文字成为画面的一部分",
        "goal": "理解标题大小、位置和主体图形的关系。",
        "steps": ["先确定海报主题。", "把标题放在最容易看到的位置。", "主体图形要和标题互相呼应。", "用一两种强调色突出重点，不要整张都抢眼。"],
        "mistakes": ["标题太小", "文字和图形分离", "颜色太杂"],
        "micro_task": "为环保主题设计一个标题位置草图。",
    },
}


for item in TECHNIQUES:
    if item["slug"] in PRODUCT_LESSON_LIBRARY:
        item.update(PRODUCT_LESSON_LIBRARY[item["slug"]])


def reference_svg_for_technique(technique):
    slug = technique["slug"]
    base = 'viewBox="0 0 560 340" xmlns="http://www.w3.org/2000/svg"'
    common_rect = '<rect x="18" y="18" width="524" height="304" rx="28" fill="#fff"/>'

    if slug == "color-warmcool":
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <rect x="52" y="58" width="204" height="210" rx="20" fill="#dbeafe"/>
          <rect x="304" y="58" width="204" height="210" rx="20" fill="#ffedd5"/>
          <circle cx="105" cy="96" r="26" fill="#bfdbfe"/>
          <circle cx="454" cy="96" r="34" fill="#facc15"/>
          <path d="M154 232 C156 178 168 140 178 110 M178 166 C142 142 112 146 86 172 M178 182 C210 156 232 158 248 188" stroke="#2563eb" stroke-width="8" fill="none" stroke-linecap="round"/>
          <path d="M406 232 C408 178 420 140 430 110 M430 166 C394 142 364 146 338 172 M430 182 C462 156 484 158 500 188" stroke="#f97316" stroke-width="8" fill="none" stroke-linecap="round"/>
          <path d="M64 246 C114 226 178 240 246 222" stroke="#22c55e" stroke-width="8" fill="none" stroke-linecap="round"/>
          <path d="M316 246 C366 226 430 240 498 222" stroke="#ef4444" stroke-width="8" fill="none" stroke-linecap="round"/>
          <text x="88" y="292" fill="#2563eb" font-size="18">冷色：安静、夜晚、清凉</text>
          <text x="334" y="292" fill="#ea580c" font-size="18">暖色：阳光、热闹、温暖</text>
        </svg>
        """
        return "color", Markup(svg), ["冷暖分区清楚", "同一主题对比明显", "颜色服务情绪"]

    if slug == "color-match":
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <rect x="142" y="150" width="210" height="116" rx="16" fill="#93c5fd"/>
          <path d="M122 158 L250 70 L376 158 Z" fill="#f97316"/>
          <rect x="176" y="190" width="46" height="76" rx="8" fill="#1d4ed8"/>
          <rect x="266" y="184" width="52" height="42" rx="8" fill="#fef3c7"/>
          <circle cx="406" cy="236" r="18" fill="#ef4444"/>
          <circle cx="434" cy="236" r="18" fill="#facc15"/>
          <text x="64" y="302" fill="#64748b" font-size="18">主色面积最大，辅助色稳定画面，点缀色只放小面积。</text>
        </svg>
        """
        return "color", Markup(svg), ["主色明确", "辅助色不抢主体", "点缀色面积小而醒目"]

    if slug == "watercolor-wash":
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <rect x="82" y="88" width="112" height="150" rx="14" fill="#93c5fd"/>
          <rect x="224" y="88" width="112" height="150" rx="14" fill="#60a5fa"/>
          <rect x="366" y="88" width="112" height="150" rx="14" fill="#38bdf8"/>
          <path d="M90 252 H472" stroke="#cbd5e1" stroke-width="5" stroke-linecap="round"/>
          <text x="70" y="292" fill="#64748b" font-size="18">色面干净，边缘整齐，内部没有明显水痕。</text>
        </svg>
        """
        return "color", Markup(svg), ["色面均匀", "边缘干净", "没有来回刷出的脏痕"]

    if slug == "watercolor-gradient":
        svg = f"""
        <svg {base} class="reference-svg">
          <defs><linearGradient id="gradBlue" x1="0%" x2="100%"><stop offset="0%" stop-color="#1d4ed8"/><stop offset="45%" stop-color="#60a5fa"/><stop offset="100%" stop-color="#eff6ff"/></linearGradient></defs>
          {common_rect}
          <rect x="72" y="104" width="420" height="110" rx="18" fill="url(#gradBlue)"/>
          <g stroke="#ffffff" stroke-width="3" opacity=".8"><path d="M156 104 v110"/><path d="M240 104 v110"/><path d="M324 104 v110"/><path d="M408 104 v110"/></g>
          <text x="82" y="260" fill="#64748b" font-size="18">深到浅连续过渡，每一格都比前一格更淡。</text>
        </svg>
        """
        return "color", Markup(svg), ["深浅层级清楚", "过渡自然", "水痕不明显"]

    if slug == "oil-pastel":
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <circle cx="278" cy="170" r="86" fill="#fb923c"/>
          <path d="M224 118 C188 166 204 226 264 252 C230 214 226 164 248 110" fill="#fed7aa"/>
          <circle cx="236" cy="120" r="24" fill="#fff7ed"/>
          <g stroke="#ea580c" stroke-width="6" stroke-linecap="round" opacity=".85">
            <path d="M230 206 C282 184 324 160 354 116"/><path d="M248 230 C306 206 344 176 372 132"/><path d="M202 176 C254 156 296 132 328 92"/>
          </g>
          <text x="86" y="292" fill="#64748b" font-size="18">浅色打底，暗部叠深色，保留高光。</text>
        </svg>
        """
        return "color", Markup(svg), ["有叠色方向", "保留高光", "暗部和亮部有区别"]

    if slug in {"hatching-light", "object-shadow"}:
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <ellipse cx="328" cy="250" rx="116" ry="24" fill="#cbd5e1"/>
          <path d="M238 82 C202 102 190 152 206 194 C226 252 308 256 342 198 C368 150 344 94 300 80 C278 72 258 74 238 82Z" fill="#fb923c"/>
          <path d="M248 84 C218 108 210 150 224 188 C240 230 294 238 324 198 C296 210 254 200 234 168 C218 140 224 106 248 84Z" fill="#fff1b8"/>
          <circle cx="240" cy="112" r="25" fill="#fff"/>
          <path d="M270 78 C280 58 300 52 320 58" fill="none" stroke="#111827" stroke-width="6" stroke-linecap="round"/>
          <path d="M226 184 l92 -66 M232 202 l102 -80 M244 218 l108 -84 M262 232 l96 -72" stroke="#9a3412" stroke-width="4" stroke-linecap="round"/>
          <text x="56" y="296" fill="#64748b" font-size="18">排线方向统一，亮灰暗过渡自然，投影方向和光源一致。</text>
        </svg>
        """
        return "light", Markup(svg), ["亮部、灰部和暗部明确", "排线方向统一", "投影方向一致"]

    if slug == "perspective-one":
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <path d="M40 128 H520" stroke="#94a3b8" stroke-width="4"/>
          <circle cx="280" cy="128" r="7" fill="#f97316"/>
          <path d="M80 300 L280 128 L480 300" fill="#fef3c7" stroke="#111827" stroke-width="5" stroke-linejoin="round"/>
          <g stroke="#14532d" stroke-width="7" stroke-linecap="round">
            <path d="M124 258 v-54 M124 214 l-26 -22 M124 214 l28 -20"/>
            <path d="M184 214 v-42 M184 182 l-18 -16 M184 182 l20 -14"/>
            <path d="M412 258 v-54 M412 214 l-28 -22 M412 214 l26 -20"/>
            <path d="M360 214 v-42 M360 182 l-20 -16 M360 182 l18 -14"/>
          </g>
          <text x="64" y="314" fill="#64748b" font-size="18">道路边线汇向同一个消失点，树越远越小。</text>
        </svg>
        """
        return "composition", Markup(svg), ["消失点明确", "近大远小关系清楚", "边线汇聚到同一点"]

    if slug == "composition":
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <rect x="62" y="74" width="154" height="116" rx="12" fill="#f8fafc" stroke="#cbd5e1" stroke-width="4"/>
          <rect x="238" y="74" width="154" height="116" rx="12" fill="#f8fafc" stroke="#cbd5e1" stroke-width="4"/>
          <rect x="414" y="74" width="92" height="116" rx="12" fill="#f8fafc" stroke="#cbd5e1" stroke-width="4"/>
          <circle cx="148" cy="132" r="34" fill="#f97316"/><circle cx="292" cy="132" r="28" fill="#3b82f6"/><circle cx="466" cy="132" r="20" fill="#22c55e"/>
          <path d="M70 214 C150 196 258 218 490 190" stroke="#111827" stroke-width="5" fill="none" stroke-linecap="round"/>
          <text x="78" y="268" fill="#64748b" font-size="18">先比较几个小构图，再选择主体清楚、留白舒服的一张。</text>
        </svg>
        """
        return "composition", Markup(svg), ["主体清楚", "留白舒服", "画面重心稳定"]

    if slug == "shape-basic":
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <rect x="162" y="168" width="190" height="94" rx="10" fill="#bfdbfe" stroke="#111827" stroke-width="5"/>
          <path d="M144 170 L258 86 L374 170 Z" fill="#fb7185" stroke="#111827" stroke-width="5"/>
          <rect x="232" y="210" width="48" height="52" fill="#fef3c7" stroke="#111827" stroke-width="4"/>
          <circle cx="318" cy="206" r="18" fill="#fde68a" stroke="#111827" stroke-width="4"/>
          <text x="68" y="302" fill="#64748b" font-size="18">复杂物体先拆成三角形、方形、圆形，再加少量细节。</text>
        </svg>
        """
        return "shape", Markup(svg), ["大形准确", "比例稳定", "细节建立在大形上"]

    if slug == "animal-simple":
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <ellipse cx="292" cy="190" rx="110" ry="62" fill="#fef3c7" stroke="#111827" stroke-width="5"/>
          <circle cx="172" cy="162" r="48" fill="#fef3c7" stroke="#111827" stroke-width="5"/>
          <path d="M140 124 L118 84 L164 108 M198 124 L226 84 L222 130" fill="#fde68a" stroke="#111827" stroke-width="5" stroke-linejoin="round"/>
          <path d="M242 242 L222 286 M310 242 L312 286 M370 210 C416 220 420 256 386 266" stroke="#111827" stroke-width="5" fill="none" stroke-linecap="round"/>
          <circle cx="154" cy="158" r="4"/><circle cx="184" cy="158" r="4"/><path d="M162 178 C172 186 184 186 194 178" stroke="#111827" stroke-width="4" fill="none"/>
          <text x="72" y="304" fill="#64748b" font-size="18">头身比例清楚，耳朵、尾巴等特征能让人认出动物。</text>
        </svg>
        """
        return "shape", Markup(svg), ["头身比例协调", "动物特征明显", "四肢位置稳定"]

    if slug in {"plant-leaf", "flower-detail"}:
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <path d="M82 264 C160 238 268 260 478 226" fill="none" stroke="#14532d" stroke-width="6" stroke-linecap="round"/>
          <g stroke="#14532d" stroke-width="6" fill="none" stroke-linecap="round"><path d="M168 246 C166 192 178 150 202 108"/><path d="M292 248 C284 188 304 132 344 82"/><path d="M416 230 C402 178 420 132 456 98"/></g>
          <g fill="#fee2e2" stroke="#111827" stroke-width="4"><ellipse cx="202" cy="104" rx="18" ry="34" transform="rotate(-28 202 104)"/><ellipse cx="226" cy="106" rx="18" ry="34" transform="rotate(26 226 106)"/><ellipse cx="214" cy="84" rx="16" ry="30"/><circle cx="214" cy="116" r="12" fill="#f97316"/><ellipse cx="344" cy="78" rx="22" ry="40" transform="rotate(-24 344 78)"/><ellipse cx="378" cy="80" rx="22" ry="40" transform="rotate(25 378 80)"/><ellipse cx="360" cy="54" rx="18" ry="34"/><circle cx="360" cy="96" r="14" fill="#f97316"/></g>
          <g fill="#86efac" stroke="#14532d" stroke-width="4"><ellipse cx="128" cy="236" rx="48" ry="14" transform="rotate(-22 128 236)"/><ellipse cx="394" cy="216" rx="54" ry="15" transform="rotate(22 394 216)"/></g>
          <text x="66" y="306" fill="#64748b" font-size="18">花瓣纹理有方向，叶片跟随茎生长，细节不抢整体。</text>
        </svg>
        """
        return "line", Markup(svg), ["花瓣层次清楚", "叶片方向正确", "细节服务整体"]

    if slug == "texture-wood":
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <rect x="88" y="82" width="384" height="170" rx="22" fill="#fed7aa" stroke="#92400e" stroke-width="5"/>
          <g stroke="#92400e" stroke-width="5" fill="none" stroke-linecap="round">
            <path d="M118 128 C190 96 286 116 430 92"/><path d="M114 168 C190 144 284 164 446 132"/><path d="M116 210 C206 184 320 198 450 174"/>
            <ellipse cx="276" cy="156" rx="44" ry="24"/><ellipse cx="276" cy="156" rx="22" ry="12"/>
          </g>
          <text x="74" y="302" fill="#64748b" font-size="18">木纹沿同一方向流动，木结处线条绕开形成年轮。</text>
        </svg>
        """
        return "line", Markup(svg), ["纹理方向统一", "有木结特征", "线条疏密有变化"]

    if slug == "texture-fur":
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <path d="M134 248 C150 116 386 84 438 220 C360 286 228 286 134 248Z" fill="#fde68a" stroke="#111827" stroke-width="5"/>
          <g stroke="#92400e" stroke-width="4" stroke-linecap="round">
            <path d="M180 208 l-18 18 M210 180 l-18 20 M244 158 l-16 22 M286 150 l-12 24 M326 164 l-8 26 M370 190 l-6 28 M220 232 l-16 18 M300 230 l-10 22 M358 224 l-8 22"/>
          </g>
          <text x="74" y="302" fill="#64748b" font-size="18">短线顺着身体方向走，暗部更密，亮部更疏。</text>
        </svg>
        """
        return "line", Markup(svg), ["毛发方向跟随结构", "疏密有变化", "短线不杂乱"]

    if slug == "texture-glass":
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <ellipse cx="280" cy="90" rx="82" ry="26" fill="none" stroke="#111827" stroke-width="5"/>
          <path d="M198 90 L224 260 M362 90 L336 260" stroke="#111827" stroke-width="5" fill="none"/>
          <ellipse cx="280" cy="260" rx="58" ry="18" fill="none" stroke="#111827" stroke-width="5"/>
          <path d="M238 116 v112 M322 112 v118" stroke="#bae6fd" stroke-width="9" stroke-linecap="round"/>
          <path d="M112 196 C214 178 334 220 456 188" stroke="#94a3b8" stroke-width="4" fill="none" opacity=".7"/>
          <text x="76" y="304" fill="#64748b" font-size="18">杯口是椭圆，高光清楚，背景线透过杯子变淡。</text>
        </svg>
        """
        return "line", Markup(svg), ["杯口椭圆正确", "高光清楚", "透明重叠关系明确"]

    if slug == "storyboard":
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <g fill="#f8fafc" stroke="#111827" stroke-width="4"><rect x="56" y="78" width="130" height="150" rx="14"/><rect x="216" y="78" width="130" height="150" rx="14"/><rect x="376" y="78" width="130" height="150" rx="14"/></g>
          <circle cx="122" cy="178" r="14" fill="#92400e"/><path d="M282 184 C280 152 292 134 308 120" stroke="#22c55e" stroke-width="6" fill="none"/><path d="M442 196 C440 142 452 112 472 88" stroke="#22c55e" stroke-width="6" fill="none"/>
          <g fill="#fef08a" stroke="#111827" stroke-width="3"><circle cx="472" cy="82" r="18"/><ellipse cx="472" cy="60" rx="12" ry="24"/><ellipse cx="492" cy="82" rx="12" ry="24" transform="rotate(58 492 82)"/><ellipse cx="452" cy="82" rx="12" ry="24" transform="rotate(-58 452 82)"/></g>
          <text x="78" y="270" font-size="18" fill="#64748b">起因</text><text x="238" y="270" font-size="18" fill="#64748b">经过</text><text x="398" y="270" font-size="18" fill="#64748b">结果</text>
        </svg>
        """
        return "composition", Markup(svg), ["三格顺序清楚", "每格有变化", "动作和结果能看懂"]

    if slug == "poster-title":
        svg = f"""
        <svg {base} class="reference-svg">
          {common_rect}
          <rect x="86" y="58" width="388" height="232" rx="20" fill="#ecfccb" stroke="#65a30d" stroke-width="5"/>
          <text x="150" y="112" font-size="38" font-weight="800" fill="#166534">保护森林</text>
          <path d="M280 146 L220 246 H340 Z" fill="#22c55e" stroke="#14532d" stroke-width="5"/><rect x="264" y="246" width="32" height="34" fill="#92400e"/>
          <text x="120" y="276" fill="#64748b" font-size="18">标题最大，主体图形呼应主题，颜色主次明确。</text>
        </svg>
        """
        return "composition", Markup(svg), ["标题醒目", "文字和图形有关系", "颜色不杂乱"]

    svg = f"""
    <svg {base} class="reference-svg">
      {common_rect}
      <g fill="none" stroke="#111827" stroke-width="5" stroke-linejoin="round">
        <rect x="120" y="122" width="106" height="96" rx="8"/>
        <circle cx="334" cy="170" r="56"/>
        <path d="M84 242 C170 210 286 230 438 202"/>
      </g>
      <text x="74" y="302" fill="#64748b" font-size="18">主体清楚，比例稳定，细节服从画面目标。</text>
    </svg>
    """
    return "composition", Markup(svg), ["主体清楚", "比例稳定", "细节服从画面目标"]


def reference_for_technique(technique):
    kind, svg, standards = reference_svg_for_technique(technique)
    return {
        "kind": kind,
        "svg": svg,
        "title": f"{technique['name']}合格作品参考",
        "standards": standards,
        "note": "这是一张符合本课目标的参考答案。孩子可以有自己的风格，但需要满足本课核心技法标准。",
    }


if __name__ == "__main__":
    init_db()
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    port = int(os.environ.get("PORT", "5000"))
    if os.environ.get("AUTO_OPEN_BROWSER", "1") == "1":
        threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    app.run(
        host="127.0.0.1",
        port=port,
        debug=debug,
        use_reloader=False,
    )
