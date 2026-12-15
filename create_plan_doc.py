from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


OUTPUT = "赛题三图书管理系统五天项目执行计划.docx"


def set_cell_shading(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_cell_margins(cell, top=100, start=110, bottom=100, end=110):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    margins = tc_pr.first_child_found_in("w:tcMar")
    if margins is None:
        margins = OxmlElement("w:tcMar")
        tc_pr.append(margins)
    for margin, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = margins.find(qn(f"w:{margin}"))
        if node is None:
            node = OxmlElement(f"w:{margin}")
            margins.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_borders(table):
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.first_child_found_in("w:tblBorders")
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = f"w:{edge}"
        element = borders.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), "4")
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), "D9D9D9")


def set_repeat_table_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_run_font(run, size=None, bold=None, color=None):
    run.font.name = "Microsoft YaHei"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Arial")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Arial")
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = RGBColor(*color)


def add_para(doc, text="", style=None, before=0, after=5, keep=False):
    p = doc.add_paragraph(style=style)
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.12
    p.paragraph_format.keep_together = keep
    run = p.add_run(text)
    set_run_font(run, 11)
    return p


def add_bullet(doc, text, level=0):
    style = "List Bullet" if level == 0 else "List Bullet 2"
    p = doc.add_paragraph(style=style)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.08
    set_run_font(p.add_run(text), 10.5)
    return p


def add_checklist(doc, items):
    for item in items:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.18)
        p.paragraph_format.first_line_indent = Inches(-0.18)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.line_spacing = 1.08
        set_run_font(p.add_run("☐ " + item), 10.5)


def add_heading(doc, text, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(11 if level == 1 else 7)
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(text)
    set_run_font(run, 15 if level == 1 else 12, True, (0, 0, 0))
    return p


def add_table(doc, headers, rows, widths=None, font_size=9.2):
    table = doc.add_table(rows=1, cols=len(headers))
    table.autofit = False
    table.style = "Table Grid"
    for i, header in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = header
        set_cell_shading(cell, "DCE6F1")
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        set_cell_margins(cell)
        for p in cell.paragraphs:
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.0
            for run in p.runs:
                set_run_font(run, font_size, True, (0, 0, 0))
    set_repeat_table_header(table.rows[0])
    for row_data in rows:
        cells = table.add_row().cells
        for i, value in enumerate(row_data):
            cells[i].text = str(value)
            cells[i].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cells[i])
            for p in cells[i].paragraphs:
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.0
                for run in p.runs:
                    set_run_font(run, font_size)
    if widths:
        for row in table.rows:
            for i, width in enumerate(widths):
                row.cells[i].width = Inches(width)
    set_table_borders(table)
    add_para(doc, "", after=2)
    return table


doc = Document()
section = doc.sections[0]
section.page_width = Inches(8.5)
section.page_height = Inches(11)
section.top_margin = Inches(0.68)
section.bottom_margin = Inches(0.68)
section.left_margin = Inches(0.72)
section.right_margin = Inches(0.72)

styles = doc.styles
for style_name in ("Normal", "Title", "Heading 1", "Heading 2"):
    style = styles[style_name]
    style.font.name = "Microsoft YaHei"
    style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    style._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
    style._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
styles["Normal"].font.size = Pt(10.5)
styles["Normal"].font.color.rgb = RGBColor(35, 35, 35)
styles["Title"].font.size = Pt(23)
styles["Title"].font.bold = True
styles["Title"].font.color.rgb = RGBColor(0, 0, 0)

title = doc.add_paragraph(style="Title")
title.paragraph_format.space_after = Pt(7)
title.alignment = WD_ALIGN_PARAGRAPH.LEFT
set_run_font(title.add_run("赛题三图书管理系统五天项目执行计划"), 23, True, (0, 0, 0))
subtitle = add_para(doc, "从空目录开始的开发任务书", after=4)
set_run_font(subtitle.runs[0], 12, False, (70, 70, 70))
add_para(doc, "提交日期 2026 年 12 月 23 日    建议开发日期 2026 年 12 月 18 日至 22 日", after=10)

add_heading(doc, "一 项目目标和执行依据", 1)
add_para(doc, "本计划用于三人小组完成赛题三【T02】图书管理系统，覆盖需求、开发、测试、部署说明、演示视频、答辩材料和提交检查。五天内优先完成赛题要求的业务闭环和交付物。赛题明确要求与本计划建议的实现方案分别说明，避免把团队方案误认为竞赛规则。")
add_para(doc, "赛题明确要求系统具备管理员端和读者端，支持注册、登录和角色区分，未登录用户不能进入业务页面，读者不能通过修改请求参数访问管理功能，核心业务流程不超过三步。系统至少包含有关联关系的图书、读者和借阅业务线，并完成图书管理、借阅、归还、预约和借阅记录查询。数据需存入 SQLite 或更高等级数据库，重启后不丢失。系统还需实现至少一个给图书业务带来价值的 AI 特色功能，支持本地部署，提供测试账号和说明，代码结构清楚且不能硬编码敏感信息。")
add_para(doc, "必须提交能运行的应用程序和完整源代码，源代码根目录需有 README.md、DESIGN.md、AGENTS.md。另需提交项目方案文档、部署与使用说明、测试用例表、3 至 5 分钟演示视频、答辩 PPT 和原创承诺书。AI Coding 开发过程需留痕，保留关键对话截图和修复记录。答辩时每位成员均需讲解并能回答代码抽问。")
add_para(doc, "日期安排按 12 月 18 日至 22 日进行五天开发，12 月 23 日提交。若实际开始日期不同，整体平移 D1 至 D5，但要保证提交日前至少留出一次完整部署复现和最终检查。成员能力与可投入时间尚未确认，以下分工先按模块平均安排。")

add_heading(doc, "二 项目方案和功能范围", 1)
add_heading(doc, "默认技术方案", 2)
add_para(doc, "建议采用 Django、SQLite 和 Django 模板页面构建单体应用。账号、页面、业务逻辑和数据库都在同一个项目内，减少前后端联调及部署复杂度。若团队已熟悉其他技术栈，可在 D1 以熟悉度、本地部署稳定性、SQLite 支持和联调成本为依据调整，并当天冻结选择。")
add_heading(doc, "核心业务流程", 2)
add_checklist(doc, [
    "管理员登录后新增图书并设置馆藏数量。",
    "读者注册登录，搜索图书并查看可借状态。",
    "有库存时读者借阅，系统创建借阅记录并扣减可借数量。",
    "读者归还图书，系统更新记录并恢复可借数量。",
    "无库存时读者预约，并能查看和取消自己的预约。",
    "管理员查看全部借阅记录，读者查看自己的借阅和预约记录。",
    "读者基于真实图书数据和个人兴趣获得 AI 推荐。",
])
add_heading(doc, "最小可行范围", 2)
add_para(doc, "五天内必须做完登录鉴权、两类角色页面、图书增删改查、图书搜索、借阅、归还、预约、取消预约、借阅和预约记录、AI 特色功能、数据持久化、本地部署说明、测试表及全部提交材料。建议暂缓罚款、消息通知、复杂预约队列、多人馆员权限、条码扫描、统计报表和移动端适配。")
add_heading(doc, "借阅规则建议", 2)
add_para(doc, "为便于在五天内实现，建议 D1 确认借阅期限为 14 天，逾期只显示状态、不计算罚款，无库存时允许预约，预约按创建时间排序。同一读者不能重复借阅同一本仍未归还的图书，也不能重复建立有效预约。这些是项目规则建议，团队应在 D1 写入项目方案并冻结。")
add_heading(doc, "AI 特色功能", 2)
add_para(doc, "主方案为图书个性化推荐。推荐服务读取系统中真实的书名、作者、分类、简介，以及读者的借阅类别或兴趣输入，再调用兼容 OpenAI API 格式的模型生成有限数量的书目和推荐理由。模型地址、模型名和密钥通过环境变量读取，不写入源码。只传递完成推荐所需的图书和兴趣信息。D1 先验证服务连通性，若不可用则切换到小组可使用的模型服务。演示备用方案为按分类和读者借阅记录筛选图书，并明确说明备用模式。")

add_heading(doc, "三 项目目录和文件落点", 1)
add_para(doc, "项目根目录为 C:\\Users\\zzy\\Documents\\ChatGPT\\图书馆管理系统。建议最终文件结构如下。")
tree = """图书管理系统/
  manage.py
  config/                 Django 配置与总路由
  accounts/               注册、登录、用户角色
  catalog/                图书模型、搜索、管理页面
  circulation/            借阅、归还、预约、记录
  recommendations/        AI 推荐服务和页面
  templates/              页面模板
    base.html
    accounts/
    catalog/
    circulation/
    recommendations/
  static/css/             页面样式
  docs/
    项目方案.md
    部署与使用说明.md
    测试用例表.csv
    演示脚本.md
    答辩提纲.md
    AI开发记录/
    提交材料/
  README.md
  DESIGN.md
  AGENTS.md
  requirements.txt
  .env.example
  .gitignore"""
for line in tree.splitlines():
    p = add_para(doc, line, after=0)
    p.paragraph_format.left_indent = Inches(0.15)
    for run in p.runs:
        set_run_font(run, 9, False, (45, 65, 85))
add_para(doc, "SQLite 数据文件、虚拟环境、缓存和包含真实密钥的 .env 不提交到源码仓库。README 说明如何从 .env.example 创建本地配置。")

add_heading(doc, "四 三人临时分工", 1)
add_table(doc, ["成员", "主要责任", "主要文件和验收结果"], [
    ["成员甲", "需求、测试、文档、视频、答辩和提交统筹", "docs/、README.md、交付清单、测试记录；按清单复现并确认材料齐全"],
    ["成员乙", "后端、数据库、账号角色、权限与借阅业务", "accounts/、catalog/、circulation/、config/；业务数据正确且服务端权限有效"],
    ["成员丙", "页面、AI 推荐、前后端联调和演示路径", "templates/、static/、recommendations/；主要操作可从页面完成且 AI 功能可演示"],
])
add_para(doc, "每天三人都参与验收。成员甲检查需求覆盖，成员乙复核数据和权限，成员丙复核页面流程。代码合并前由另一名成员实际启动或操作验证。每人都要能讲清自己负责模块的数据输入、处理过程和结果。")
add_heading(doc, "任务执行和交接方法", 2)
add_checklist(doc, [
    "每天开始先打开任务表，确认当天目标、前置依赖、代码版本和负责人。",
    "开始任务前同步最新代码，确认要修改的文件和操作范围。",
    "每完成一个小步骤就运行对应页面、命令或测试，不把未经验证的改动累积到最后。",
    "提交代码或文档时说明修改文件、验证命令、实际结果和遗留问题。",
    "任务交接时提供可复现的操作步骤和测试账号，不只发送“已完成”。",
    "每天结束由三人对照验收条件复盘，阻塞项登记负责人和最晚处理时间。",
])

days = [
    ("D1 需求冻结和项目骨架", "当天结束必须有可启动项目、数据库设计、冻结的最小范围和 AI 服务连通结论。", [
        ("成员甲", [
            "在 docs/项目方案.md 写项目名称、目标用户和读者及管理员的使用场景。",
            "把赛题硬性要求整理为要求、对应功能、验证方法、负责人四列清单。",
            "将功能分为必须完成和暂缓，确认五天内不做罚款、消息通知、条码扫描等扩展。",
            "把借阅期限、逾期展示、预约规则、重复借阅处理写入规则初稿，和另外两人当天确认。",
            "创建任务表和 docs/测试用例表.csv，录入登录、权限、图书、借还、预约、数据恢复和 AI 场景。",
        ]),
        ("成员乙", [
            "在 PowerShell 进入项目根目录，运行 py -m venv .venv 创建 Python 虚拟环境。",
            "运行 .venv\\Scripts\\Activate.ps1 激活环境，再安装 Django、python-dotenv 和 requests。",
            "运行 pip freeze > requirements.txt 保存依赖清单，并确认文件位于项目根目录。",
            "运行 django-admin startproject config . 创建 Django 配置项目。",
            "依次运行 python manage.py startapp accounts、catalog、circulation、recommendations 创建四个应用。",
            "创建 .gitignore，忽略虚拟环境、数据库、.env 和缓存文件。",
            "创建 .env.example，列出 SECRET_KEY、AI_BASE_URL、AI_API_KEY、AI_MODEL 配置名，不填真实密钥。",
            "先在 accounts/models.py 定义自定义用户角色，再在 settings.py 配置 AUTH_USER_MODEL，避免首次迁移后更换用户模型。",
            "在 catalog/models.py 定义 Book，在 circulation/models.py 定义 BorrowRecord 和 Reservation。",
            "在 DESIGN.md 写出用户、图书、借阅、预约的外键关系及状态变化规则。",
            "运行 python manage.py makemigrations 和 python manage.py migrate，确认数据库迁移成功。",
            "运行 python manage.py createsuperuser 创建管理员，再运行 python manage.py runserver 验证页面可访问。",
            "保存迁移成功输出、依赖清单和启动截图，作为 D1 验收证据。",
        ]),
        ("成员丙", [
            "画出登录、注册、管理员图书管理、读者图书列表、详情、借阅记录、预约记录和推荐页面草图。",
            "为每页标出按钮、输入、成功提示、错误提示和跳转关系。",
            "画出借阅、归还和预约操作路径，检查每条核心流程不超过三步。",
            "在本机创建不纳入 Git 的 .env，填写获准使用的 AI 服务地址、模型名和密钥。",
            "用 requests 发起一次最小 AI 请求，检查 HTTP 状态码、响应格式和是否能返回文本。",
            "连接成功后只记录服务名称和所需配置项，不在记录中保留密钥。",
            "记录模型不可用时的备用推荐路径和页面提示。",
        ]),
    ], [
        "在根目录执行 Django 配置检查，结果无错误。",
        "本地能启动项目并访问页面。",
        "DESIGN.md 已有模型关联草案，项目方案已列出硬性要求和暂缓功能。",
        "AI 连通性已验证或替代服务已明确。",
        "复盘后确认 D2 的账号、图书模型和页面依赖均已具备。",
    ]),
    ("D2 账号权限和图书管理", "当天结束必须能用管理员管理图书、用读者查询图书，并通过越权检查。", [
        ("成员甲", [
            "按 README 草稿创建管理员账号和读者账号，使用仅供演示的临时口令。",
            "在部署说明中记录测试账号的角色和重置方式，不使用组员个人密码。",
            "验证正确密码登录、错误密码登录、退出和角色页面跳转。",
            "用浏览器地址栏直接打开管理员图书管理 URL，记录页面实际响应。",
            "用开发者工具或 curl 重放新增图书请求，确认服务端拒绝且数据库未新增图书。",
            "测试空书名、负库存、重复 ISBN 等异常输入。",
            "将操作、预期、实际和通过状态写入 docs/测试用例表.csv。",
            "把失败项登记在任务表，指定修复人和复测人。",
        ]),
        ("成员乙", [
            "实现读者注册，服务端强制新用户角色为读者。",
            "实现登录、退出和未登录页面拦截。",
            "实现服务端管理员角色校验，确保不能靠修改请求参数越权。",
            "将角色校验放到 view 或通用权限装饰器中，逐个检查所有新增、修改和下架入口。",
            "实现图书新增、修改、列表、搜索和详情查询。",
            "校验书名、ISBN、库存等输入，处理重复 ISBN。",
            "检查图书下架是否影响已有借阅记录，优先下架而不是物理删除。",
            "实现受控的管理员账号创建方法，并写入部署说明初稿。",
        ]),
        ("成员丙", [
            "在 templates/accounts/ 完成登录和注册页面。",
            "在 templates/catalog/ 完成图书列表、详情、新增和编辑页面。",
            "在 templates/base.html 加入登录状态及角色对应导航。",
            "管理员看到图书管理入口，读者看到查询入口。",
            "显示图书总量、可借数量和不可借状态，添加表单成功与错误提示。",
            "逐个连接成员乙的视图和路由，检查页面真实提交后能落库。",
            "确认表单错误会显示字段提示，成功提交后能在列表看到新数据。",
            "截取管理员新增图书和读者查询图书的页面作为验收证据。",
        ]),
    ], [
        "管理员能新增、修改和搜索图书。",
        "读者能搜索并查看图书详情。",
        "未登录用户不能进入业务页面。",
        "读者直接打开管理地址或提交管理请求均被拒绝。",
        "重启后图书数据仍存在。",
    ]),
    ("D3 借阅闭环和预约记录", "当天结束必须能从管理员建书开始，完成读者借阅、归还和记录查询。", [
        ("成员甲", [
            "使用库存为 1 的图书执行借阅流程，确认库存变为 0 且生成记录。",
            "再尝试借阅该书，确认不能重复借阅，并测试无库存预约。",
            "执行归还，检查借阅状态、归还日期和可借数量。",
            "执行预约和取消预约，检查对应状态和记录。",
            "重启程序，确认库存、借阅记录和预约记录保留。",
            "测试他人记录访问、重复预约、非法归还和无效图书编号。",
        ]),
        ("成员乙", [
            "实现借阅服务，检查当前用户角色及图书可借数量。",
            "在同一数据库事务中创建借阅记录并扣减可借数量。",
            "补上库存为零、图书不存在和重复借阅三种拒绝分支。",
            "实现归还，限制只能归还有效借阅，并更新归还日期和库存。",
            "测试同一借阅记录重复提交归还，确认库存不会被重复增加。",
            "无库存时允许创建预约，阻止同一读者重复建立有效预约。",
            "保存预约创建时间，并把预约状态限制为清楚定义的状态值。",
            "实现预约取消和非法状态变更拦截。",
            "实现读者仅查询自己的借阅和预约记录、管理员查询全部记录。",
            "检查查询条件直接使用当前登录用户，不能信任 URL 中传入的用户编号。",
            "按应还日期计算逾期展示状态，不实现罚款。",
        ]),
        ("成员丙", [
            "在图书详情页按库存显示借阅或预约入口。",
            "完成借阅记录页，显示借出日期、应还日期、状态和归还入口。",
            "完成预约记录页，显示预约时间、状态和取消入口。",
            "确保读者记录查询按登录用户过滤，不能通过修改 URL 看他人记录。",
            "逐条实际操作借阅、归还、预约和取消，确认每条路径不超过三步。",
            "检查页面库存、记录状态与数据库数据一致。",
            "统一各操作后的成功和失败提示，并检查快速重复点击不会重复提交。",
            "把演示数据和复位方式写入 docs/演示脚本.md。",
        ]),
    ], [
        "业务闭环可从页面连续演示，不需手动改数据库。",
        "库存与借阅记录保持一致，预约记录状态正确。",
        "读者只能看自己的记录，管理员能看全部记录。",
        "复盘将问题按提交阻断、演示影响和可暂缓分类。",
    ]),
    ("D4 AI 功能和完整文档", "当天结束必须有可操作的 AI 推荐、主要功能联调完成和所有文档初稿。", [
        ("成员甲", [
            "完成根目录 README.md，写环境要求、安装、配置、迁移、测试账号创建和启动步骤。",
            "完成根目录 DESIGN.md，写架构、角色、页面、数据关系、业务规则和 AI 数据流。",
            "完成根目录 AGENTS.md，写目录结构、编码约定、AI Coding 留痕要求和协作规则。",
            "完成 docs/项目方案.md，包含目标用户、需求、功能范围、暂缓项和 AI 价值。",
            "完成 docs/部署与使用说明.md，写部署步骤和管理员、读者测试账号使用方式。",
            "补全测试用例表实际结果，整理关键 AI 对话截图和修复记录。",
            "创建 docs/演示脚本.md，列出录屏步骤、操作账号和讲解重点。",
        ]),
        ("成员乙", [
            "复查所有写操作的登录和角色限制。",
            "复查读者借阅记录与预约记录按当前用户过滤。",
            "复查借阅、归还、预约状态转换及库存事务一致性。",
            "测试空数据、异常编号、非法输入和重复操作。",
            "修复权限、数据一致性和闭环问题，不再重做数据库结构。",
        ]),
        ("成员丙", [
            "在 recommendations/services.py 从数据库读取书名、作者、分类、简介及读者借阅类别。",
            "推荐输入中排除用户姓名、邮箱、密码等身份信息，只保留必要偏好和图书资料。",
            "构造 AI 请求并限制模型返回的推荐书目数量。",
            "在提示中要求模型只从提供的馆藏列表中选择，并返回书名和简短理由。",
            "校验模型返回的书名存在于本系统图书库。",
            "对无法解析的模型输出做结构校验，失败时返回可读提示而不是报错页面。",
            "完成推荐页面，展示推荐书目和推荐理由。",
            "处理无密钥、超时、服务错误和模型返回格式异常。",
            "确认密钥来自环境变量且未写入源码、截图或 Git 历史。",
            "演练备用推荐路径，并标明页面当前使用的推荐模式。",
        ]),
    ], [
        "AI 功能实际使用数据库中的图书数据并返回可解释结果。",
        "AI 服务失败时有明确提示或可用备用推荐。",
        "所有要求的文档均有完整初稿，测试结果没有虚报。",
        "三人列出 D5 必须修复的问题，D5 不再增加核心功能。",
    ]),
    ("D5 回归部署演示和提交", "当天只做修复、验收、演示和打包，不增加核心功能。", [
        ("成员甲", [
            "请未负责部署的组员按 README 从干净环境重新安装和启动。",
            "复制源码到临时目录，逐条按 README 命令执行安装、配置、迁移和启动。",
            "检查 .env.example 中每个配置项都有用途说明，并确认真实 .env 没有进入提交目录。",
            "记录并修正文档中缺失的依赖、命令、环境变量和账号说明。",
            "检查项目方案、部署说明、测试表、视频、PPT 和原创承诺书均存在。",
            "将材料整理到 docs/提交材料/，检查文件能打开、命名清楚。",
            "确认提交包不包含虚拟环境、缓存、临时数据库和真实密钥。",
            "检查最终源码目录可压缩，文档和视频能打开，文件名没有临时或草稿标记。",
            "生成最终交付清单并逐项打勾。",
        ]),
        ("成员乙", [
            "运行 Django 配置检查和全部自动化测试。",
            "运行 python manage.py check，再运行 python manage.py test，并保存终端结果。",
            "以管理员身份完成新增图书、修改库存和查看全部借阅记录。",
            "以读者身份完成查询、借阅、归还、预约、取消和记录查询。",
            "测试未登录访问、读者访问管理员功能和他人记录。",
            "关闭并重启程序，确认图书及业务数据持久化。",
            "将发现的问题按阻断、重要、轻微排序，优先修复阻断和重要问题。",
            "填写测试表最终实际结果，只修复阻断演示或交付的问题。",
        ]),
        ("成员丙", [
            "按演示脚本使用干净测试数据完整操作一次。",
            "录制 3 至 5 分钟视频，覆盖管理员图书管理、读者借阅闭环和 AI 推荐。",
            "录制前重置演示数据、关闭无关窗口，测试麦克风并确认页面文字清晰。",
            "录制后完整观看一次，检查时长、声音、操作流程和画面中的敏感信息。",
            "确认录屏不显示密钥、个人信息和无关窗口，声音与页面清楚。",
            "制作答辩 PPT，为三名成员各安排讲解页面。",
            "组织代码抽问，轮流解释鉴权、库存变化、表关联和 AI 数据流。",
            "每人准备自己模块的关键文件路径、关键函数和一个边界场景解释。",
            "演练 AI 服务不可用时的备用展示步骤。",
        ]),
    ], [
        "按部署文档能启动应用，测试账号和角色说明准确。",
        "管理员和读者主流程及权限经过实际验证，重启后数据保留。",
        "README.md、DESIGN.md、AGENTS.md 均在源码根目录。",
        "方案、部署说明、测试表、视频、PPT、原创承诺书和 AI 留痕齐全。",
        "每位成员都操作过系统并能解释至少一个模块。",
    ]),
]

add_heading(doc, "五 五天逐日执行安排", 1)
for day_title, goal, owners, checks in days:
    add_heading(doc, day_title, 2)
    add_para(doc, goal, after=4)
    for owner, tasks in owners:
        p = add_para(doc, owner, before=3, after=2)
        set_run_font(p.runs[0], 10.5, True, (35, 55, 75))
        add_checklist(doc, tasks)
    p = add_para(doc, "当天验收", before=3, after=2)
    set_run_font(p.runs[0], 10.5, True, (35, 55, 75))
    add_checklist(doc, checks)

add_heading(doc, "六 测试用例最低范围", 1)
add_para(doc, "测试表放在 docs/测试用例表.csv。每条用例都记录编号、测试场景、前置条件、操作步骤、预期结果、实际结果、是否通过和问题记录。")
add_table(doc, ["编号", "测试场景", "预期结果"], [
    ["T01", "正确账号密码登录", "按角色进入对应页面"],
    ["T02", "错误密码登录", "登录失败并显示提示"],
    ["T03", "未登录访问业务页", "要求先登录"],
    ["T04", "读者访问管理员页面或提交管理请求", "服务端拒绝操作"],
    ["T05", "读者访问他人借阅记录", "不返回他人记录"],
    ["T06", "管理员新增图书", "图书保存并出现在列表"],
    ["T07", "有库存时借阅", "创建借阅记录并减少可借数量"],
    ["T08", "归还有效借阅", "状态更新并恢复可借数量"],
    ["T09", "无库存时预约", "创建预约记录"],
    ["T10", "重复预约同一本书", "拒绝或提示已有有效预约"],
    ["T11", "重复借阅仍未归还的图书", "按已确认规则拒绝"],
    ["T12", "非法归还或状态操作", "拒绝操作且数据不变"],
    ["T13", "逾期记录查询", "显示逾期状态"],
    ["T14", "重启后查询数据", "图书及业务记录仍存在"],
    ["T15", "AI 服务超时或不可用", "显示提示或进入备用推荐"],
    ["T16", "空数据、异常编号或超长输入", "提示输入问题且程序不崩溃"],
], widths=[0.55, 2.45, 3.9], font_size=8.4)

add_heading(doc, "七 演示视频和答辩安排", 1)
add_para(doc, "演示视频控制在 3 至 5 分钟，录制前先用测试数据完整走一遍，避免现场等待或临时创建资料。")
add_checklist(doc, [
    "开场介绍项目目标以及管理员和读者两类角色。",
    "管理员登录，新增一本图书并展示库存。",
    "读者登录，搜索图书并完成借阅。",
    "展示借阅记录并执行归还，确认库存恢复。",
    "展示无库存预约和预约记录。",
    "展示 AI 推荐及推荐理由。",
    "结尾说明本地运行方式、SQLite 数据持久化和权限控制。",
])
add_para(doc, "答辩 PPT 需给三名成员分别安排讲解内容。建议成员甲讲需求和项目方案，成员乙讲数据库、权限与借阅业务，成员丙讲页面、AI 功能和演示。每人准备解释所负责代码的输入、处理、数据变化和错误处理。")

add_heading(doc, "八 风险和处理办法", 1)
add_table(doc, ["风险", "预警信号", "提前检查和处理"], [
    ["AI 服务无法连接", "D1 测试请求失败、没有可用密钥", "D1 验证；立即切换到可用服务，备用推荐必须可演示"],
    ["框架学习拖慢开发", "D1 项目无法启动或团队不了解核心结构", "当天选团队熟悉方案；保留单体架构和 SQLite，避免新技术堆叠"],
    ["页面与业务接口联调晚", "D2 页面仍使用静态数据", "D2 结束前完成一条真实图书查询；页面按已冻结字段开发"],
    ["权限只做在前端", "隐藏按钮后仍能直接访问管理请求", "D2 用读者账号直接请求管理操作，必须由服务端拒绝"],
    ["数据库设计返工", "借阅库存和记录状态无法保持一致", "D1 冻结字段和规则；借阅与库存更新使用数据库事务"],
    ["材料和视频赶工", "D4 文档仍为空，演示流程未走通", "D4 完成初稿和脚本；D5 留整天用于复现、录制和打包"],
    ["五天内功能超范围", "核心闭环未完成却开始做扩展功能", "按必须范围排序，暂停罚款、通知、报表等非必需内容"],
])

add_heading(doc, "九 Git 协作和 AI Coding 留痕", 1)
add_checklist(doc, [
    "在项目根目录初始化 Git 并确认提交只包含源码、配置样例和文档。",
    "每人按模块提交，提交说明写实际内容，例如“增加读者借阅记录查询”。",
    "合并前由另一名成员运行或操作验证，出现问题先登记复现步骤再修复。",
    "每天开始时确认当天任务和阻塞项，结束时更新任务状态并做短复盘。",
    "将 AI Coding 关键对话截图放在 docs/AI开发记录/，按日期和用途命名。",
    "记录 AI 生成代码后人工检查、修改和测试的内容，保留重要修复前后说明。",
    "不要将真实密钥、私人账号密码或含敏感信息的截图提交到仓库。",
])

add_heading(doc, "十 最终交付核对清单", 1)
add_table(doc, ["交付物", "位置建议", "验收证据"], [
    ["可运行应用及完整源代码", "项目根目录", "干净环境可按说明安装和启动"],
    ["README.md", "项目根目录", "环境、安装、配置、迁移、测试账号和启动步骤齐全"],
    ["DESIGN.md", "项目根目录", "架构、数据库表、关系和业务流程清晰"],
    ["AGENTS.md", "项目根目录", "结构说明、编码约定和 AI 协作规则齐全"],
    ["项目方案文档", "docs/项目方案.md", "用户需求、功能定义和 AI 特色功能说明齐全"],
    ["部署与使用说明", "docs/部署与使用说明.md", "部署步骤可复现，测试账号角色明确"],
    ["测试用例表", "docs/测试用例表.csv", "主要功能和边界情况有实际测试结果"],
    ["AI Coding 留痕", "docs/AI开发记录/", "关键对话截图和修复记录可查看"],
    ["演示视频", "docs/提交材料/", "3 至 5 分钟，覆盖核心流程和 AI 功能"],
    ["答辩 PPT", "docs/提交材料/", "三位成员均有对应讲解页面"],
    ["原创承诺书", "docs/提交材料/", "文件齐全且按主办方要求签署"],
])

add_heading(doc, "十一 提交前最后一步", 1)
add_para(doc, "12 月 23 日提交前，由三人共同逐项检查最终文件清单。至少一名没有负责部署的成员从干净环境按 README 独立启动应用；管理员和读者测试账号各走一遍主流程；重启后检查数据库数据；打开视频和 PPT 确认内容完整。未验证的项目在测试表中如实记录，不标为通过。")

footer = section.footer.paragraphs[0]
footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
set_run_font(footer.add_run("赛题三图书管理系统项目执行计划    2026 年 12 月"), 8, False, (100, 100, 100))

doc.core_properties.title = "赛题三图书管理系统五天项目执行计划"
doc.core_properties.subject = "三人小组开发、测试、文档和提交任务书"
doc.core_properties.author = ""
doc.save(OUTPUT)
print(OUTPUT)
