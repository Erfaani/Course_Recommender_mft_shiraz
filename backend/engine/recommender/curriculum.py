"""The skill graph behind the roadmap: what builds on what.

This is the only hand-written knowledge in the planner, and it is deliberately
about **subjects, never about courses**. It says "machine learning builds on
Python"; it never says the institute teaches either. Which course teaches a skill
is read from the live catalogue by matching the course *title*, so a renamed,
added or archived course is picked up on the next sync with no edit here, and a
skill nobody teaches surfaces as a gap instead of a made-up course.

Titles only, on purpose: the extracted keywords list related topics as readily as
taught ones (the ICDL page carries «حسابداری», the Python page «یادگیری ماشین»),
and treating those as "teaches" is exactly how the previous planner put machine
learning before Python.

Edges come from two places and the planner reports which one it used:

* ``Skill.needs`` below: ordinary subject knowledge.
* The prerequisites the institute publishes, parsed by
  :func:`published_requirements`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

from common.enums import DifficultyLevel, InterestArea
from engine.nlp.persian import ZWNJ, contains_term, normalize

if TYPE_CHECKING:  # pragma: no cover
    from catalog.models import Course

_NONE = DifficultyLevel.NONE
_BEG = DifficultyLevel.BEGINNER
_INT = DifficultyLevel.INTERMEDIATE
_ADV = DifficultyLevel.ADVANCED


@dataclass(frozen=True, slots=True)
class Skill:
    """One teachable competency."""

    id: str
    name_fa: str
    level: DifficultyLevel
    #: A course teaches this skill when its title contains one of these.
    titles: tuple[str, ...]
    #: What the learner works towards. An aim, not a promised outcome.
    aim_fa: str
    needs: tuple[str, ...] = ()
    #: Extra wordings used only to recognise the skill in prerequisites and in
    #: a visitor's own text.
    aliases: tuple[str, ...] = ()
    #: A title containing one of these does not teach the skill after all.
    excludes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Track:
    """An ordered set of target skills for one interest."""

    id: str
    interest: InterestArea
    title_fa: str
    targets: tuple[str, ...]
    #: Text that selects this track over the interest's default one. The first
    #: track listed for an interest is its default.
    hints: tuple[str, ...] = ()
    #: Useful but optional once the main targets fit.
    electives: tuple[str, ...] = ()
    #: Skill -> interchangeable skills ("Python" or "C++" as a first language).
    substitutes: tuple[tuple[str, tuple[str, ...]], ...] = ()
    #: Titles of packages that cover several targets in one purchase.
    bundles: tuple[str, ...] = ()


def _s(*args, **kwargs) -> Skill:
    return Skill(*args, **kwargs)


_SKILLS: tuple[Skill, ...] = (
    # ------------------------------------------------------- shared foundations
    _s("computer_basics", "کار با کامپیوتر و ویندوز", _NONE,
       ("icdl", "مبانی رایانه", "مبانی کامپیوتر"),
       "کار روان با ویندوز، فایل‌ها و نرم‌افزارهای اداری",
       aliases=("ویندوز", "رایانه", "کاربری کامپیوتر", "آشنایی با کامپیوتر")),
    _s("excel_basics", "اکسل", _BEG,
       ("پکیج جامع اکسل", "اکسل مقدماتی", "اکسل (مقدماتی"),
       "ساخت جدول، فرمول‌نویسی و گزارش‌گیری در اکسل",
       aliases=("اکسل", "excel", "excel مقدماتی")),
    _s("excel_advanced", "اکسل پیشرفته", _ADV,
       ("اکسل پیشرفته", "excel 2021 expert"),
       "مدل‌سازی و تحلیل پیشرفته در اکسل", needs=("excel_basics",)),
    # -------------------------------------------------------------- programming
    _s("programming_basics", "الگوریتم و منطق برنامه‌نویسی", _NONE,
       ("الگوریتم", "مبانی برنامه نویسی", "مقدمات برنامه نویسی"),
       "شکستن مسئله به گام‌های روشن و فهم شرط و حلقه",
       aliases=("اصول برنامه نویسی",)),
    _s("python", "پایتون", _BEG, ("پایتون", "python"),
       "نوشتن برنامه‌های کامل و خوانا با پایتون",
       needs=("programming_basics",), excludes=("machine learning", "ماشین لرنینگ")),
    _s("cpp", "برنامه‌نویسی ++C", _BEG, ("c++", "++c", "سی پلاس پلاس"),
       "نوشتن برنامه با ++C و درک نزدیک‌تر از حافظه و ساختار داده",
       needs=("programming_basics",)),
    _s("csharp", "سی‌شارپ", _BEG, ("c#", "#c", "سی شارپ"),
       "نوشتن برنامه‌های شی‌گرا با سی‌شارپ", needs=("programming_basics",)),
    _s("java", "جاوا", _BEG, ("جاوا", "java"),
       "نوشتن برنامه‌های شی‌گرا با جاوا", needs=("programming_basics",)),
    _s("web_basics", "HTML و CSS", _BEG,
       ("web design pack", "web design", "وب دیزاین", "طراحی وب", "html"),
       "ساخت صفحه‌های وب مرتب و واکنش‌گرا",
       aliases=("html/css", "css", "مفاهیم وب", "وب دیزاین یک", "طراحی سایت"),
       excludes=("javascript",)),
    _s("javascript", "جاوااسکریپت", _INT, ("javascript", "جاوااسکریپت", "جاوا اسکریپت"),
       "افزودن رفتار و تعامل به صفحه‌های وب", needs=("web_basics",)),
    _s("react", "ری‌اکت", _ADV, ("react", "reactjs", "ری اکت"),
       "ساخت رابط کاربری با کامپوننت‌ها", needs=("javascript",)),
    _s("django", "جنگو", _INT, ("django", "جنگو"),
       "ساخت بخش سمت سرور یک وب‌سایت با پایتون",
       needs=("python", "web_basics"), aliases=("بک اند", "backend", "back end")),
    _s("php", "PHP", _INT, ("php", "laravel", "لاراول"),
       "ساخت بخش سمت سرور یک وب‌سایت با PHP", needs=("web_basics",)),
    # ----------------------------------------------------- data and intelligence
    _s("statistics", "آمار و احتمال", _BEG, ("آمار و احتمال", "آمار کاربردی"),
       "فهم توزیع، میانگین، پراکندگی و همبستگی",
       aliases=("آمار", "احتمال", "ریاضیات پایه", "جبر خطی")),
    _s("data_analysis", "تحلیل داده با پایتون", _BEG,
       ("تحلیل داده", "آنالیز داده", "data analysis", "علم داده"),
       "آماده‌سازی، خلاصه‌سازی و نمایش داده", needs=("python",)),
    _s("machine_learning", "یادگیری ماشین", _INT,
       ("machine learning", "ماشین لرنینگ", "یادگیری ماشین"),
       "ساخت و ارزیابی مدل‌های پیش‌بینی روی داده واقعی",
       needs=("python", "statistics", "data_analysis")),
    _s("deep_learning", "یادگیری عمیق", _ADV, ("deep learning", "یادگیری عمیق"),
       "کار با شبکه‌های عصبی برای تصویر و متن", needs=("machine_learning",),
       aliases=("شبکه عصبی", "شبکه های عصبی")),
    _s("power_bi", "Power BI", _INT, ("powerbi", "power bi", "پاوربی آی", "پاور بی آی"),
       "ساخت داشبورد مدیریتی از داده خام", needs=("excel_basics",),
       aliases=("هوش تجاری", "داشبورد")),
    _s("ai_everyday", "کاربردهای روزمره هوش مصنوعی", _NONE,
       ("کاربردهای روزمره هوش مصنوعی",),
       "استفاده از ابزارهای آماده هوش مصنوعی در کارهای روزمره"),
    # ---------------------------------------------------------------------- web
    _s("wordpress", "وردپرس", _BEG, ("وردپرس", "wordpress"),
       "راه‌اندازی و مدیریت یک سایت واقعی بدون کدنویسی سنگین"),
    _s("seo", "سئو", _INT, ("سئو", "seo"),
       "بهتر دیده شدن سایت در نتایج جست‌وجو", needs=("wordpress",),
       aliases=("بهینه سازی موتورهای جستجو",)),
    # ------------------------------------------------------------------ graphic
    _s("photoshop", "فتوشاپ", _BEG, ("فتوشاپ", "photoshop"),
       "ویرایش تصویر و ساخت طرح‌های گرافیکی",
       excludes=("رتوش", "طراحی لباس", "معماری")),
    _s("illustrator", "ایلاستریتور", _BEG, ("ایلاستریتور", "illustrator"),
       "طراحی برداری: لوگو، آیکون و تصویرسازی",
       aliases=("کورل", "وکتوری", "طراحی لوگو"), excludes=("طراحی لباس",)),
    _s("indesign", "ایندیزاین", _INT, ("ایندیزاین", "indesign"),
       "صفحه‌آرایی کتاب، مجله و کاتالوگ", needs=("photoshop",)),
    _s("typography", "تایپوگرافی", _INT, ("تایپوگرافی", "طراحی حروف"),
       "طراحی با حروف و نوشته‌نگاره", needs=("illustrator",)),
    _s("character_design", "طراحی کاراکتر و نقاشی دیجیتال", _BEG,
       ("نقاشی دیجیتال 1", "نقاشی دیجیتال (مقدماتی"),
       "طراحی کاراکتر و رنگ‌آمیزی دیجیتال در سطح مقدماتی",
       aliases=("طراحی کاراکتر", "نقاشی دیجیتال", "تصویرسازی")),
    _s("character_design_advanced", "نقاشی دیجیتال پیشرفته", _ADV,
       ("نقاشی دیجیتال (پیشرفته", "نقاشی دیجیتال 2"),
       "ساخت کاراکتر کامل با نور، حجم و حالت", needs=("character_design",)),
    # --------------------------------------------------------------- accounting
    _s("accounting_core", "حسابداری پایه تا بازار کار", _BEG,
       ("حسابداری جامع", "حسابداری ویژه بازار کار", "حسابداری مقدماتی", "اصول حسابداری"),
       "ثبت اسناد، دفاتر و تهیه صورت‌های مالی پایه",
       aliases=("حسابداری", "کارشناسی حسابداری", "دیپلم حسابداری")),
    _s("accounting_software", "نرم‌افزار مالی", _BEG,
       ("نرم افزار مالی", "سپیدار", "هلو", "رافع"),
       "ثبت و گزارش‌گیری در یک نرم‌افزار مالی واقعی", needs=("accounting_core",)),
    _s("accounting_excel", "اکسل در حسابداری", _BEG,
       ("اکسل در حسابداری",),
       "سرعت گرفتن در محاسبه و گزارش مالی با اکسل", needs=("accounting_core",)),
    _s("payroll", "حقوق و دستمزد", _INT, ("حقوق و دستمزد",),
       "محاسبه حقوق، بیمه و مالیات پرسنل", needs=("accounting_core", "excel_basics")),
    _s("tax_accounting", "حسابداری مالیاتی", _INT,
       ("حسابداری مالیاتی", "اظهارنامه مالیاتی"),
       "آماده‌سازی اظهارنامه و تکالیف مالیاتی", needs=("accounting_core",)),
    _s("industrial_accounting", "حسابداری صنعتی", _INT, ("حسابداری صنعتی", "بهای تمام شده"),
       "محاسبه بهای تمام‌شده در تولید", needs=("accounting_core",)),
    _s("audit", "حسابرسی و دادرسی", _ADV,
       ("حسابرسی و دادرسی", "حسابرسی بیمه", "حسابرسی"),
       "بررسی اسناد و دفاع از آن‌ها در رسیدگی رسمی",
       needs=("tax_accounting",)),
    _s("ai_accounting", "هوش مصنوعی در حسابداری", _INT, ("هوش مصنوعی در حسابداری",),
       "استفاده از ابزارهای هوش مصنوعی در کار مالی", needs=("accounting_core",)),
    # ------------------------------------------------------------- architecture
    _s("drafting", "نقشه‌کشی", _BEG, ("نقشه کشی", "رسم فنی"),
       "خواندن و ترسیم درست نقشه‌های ساختمانی",
       aliases=("نقشه خوانی", "اصول نقشه کشی")),
    _s("autocad", "اتوکد", _BEG, ("اتوکد", "autocad"),
       "ترسیم نقشه دقیق دوبعدی", needs=("drafting",), aliases=("اتوکد دوبعدی",)),
    _s("revit", "رویت", _INT, ("revit", "رویت"),
       "مدل‌سازی اطلاعات ساختمان و گرفتن نقشه از مدل", needs=("autocad",),
       aliases=("bim",)),
    _s("sketchup", "اسکچاپ", _INT, ("sketchup", "sketch up", "اسکچاپ"),
       "مدل‌سازی سریع سه‌بعدی و رندر", needs=("autocad",)),
    _s("three_d_max", "تری‌دی‌مکس", _INT, ("3d max", "3ds max", "تری دی مکس"),
       "مدل‌سازی و رندر واقع‌نما", needs=("autocad",), aliases=("مدل سازی سه بعدی",)),
    _s("facade", "طراحی نما", _INT, ("طراحی نما",),
       "طراحی نمای ساختمان متناسب با اجرا", needs=("sketchup",)),
    _s("interior_basic", "طراحی داخلی مقدماتی", _BEG, ("دکوراسیون داخلی مقدماتی",),
       "شناخت فضا، رنگ و چیدمان", aliases=("طراحی داخلی مقدماتی",)),
    _s("interior_intermediate", "طراحی داخلی متوسط", _INT, ("دکوراسیون داخلی متوسط",),
       "طراحی کامل یک فضای مسکونی", needs=("interior_basic",)),
    _s("interior_advanced", "طراحی داخلی پیشرفته", _ADV, ("دکوراسیون داخلی پیشرفته",),
       "طراحی و آماده‌سازی پروژه برای اجرا", needs=("interior_intermediate",)),
    # ------------------------------------------------------ network and security
    _s("network_basics", "مبانی شبکه", _BEG,
       ("network", "network+", "+ network", "نتورک پلاس", "مبانی شبکه"),
       "فهم اجزا، آدرس‌دهی و عیب‌یابی شبکه",
       excludes=("neural",), aliases=("شبکه", "نتورک")),
    _s("cisco", "سیسکو CCNA", _INT, ("ccna", "سیسکو", "cisco"),
       "پیکربندی سوئیچ و روتر", needs=("network_basics",)),
    _s("linux", "لینوکس", _INT, ("لینوکس", "linux", "lpic"),
       "مدیریت سرور لینوکس از خط فرمان", needs=("network_basics",)),
    _s("windows_server", "ویندوز سرور", _INT, ("ویندوز سرور", "windows server", "mcsa"),
       "راه‌اندازی سرویس‌های شبکه روی ویندوز سرور", needs=("network_basics",)),
    _s("security", "امنیت و تست نفوذ", _ADV,
       ("امنیت شبکه", "تست نفوذ", "security+", "ceh", "هک اخلاقی"),
       "شناخت حمله‌های رایج و ایمن‌سازی سامانه‌ها",
       needs=("network_basics", "linux"), aliases=("امنیت", "هک", "نفوذ")),
    # ------------------------------------------------------------- film and photo
    _s("screenwriting", "فیلم‌نامه‌نویسی", _BEG, ("فیلم نامه نویسی", "فیلمنامه نویسی"),
       "ساخت داستان، شخصیت و صحنه", excludes=("پیشرفته",)),
    _s("screenwriting_advanced", "فیلم‌نامه‌نویسی پیشرفته", _ADV,
       ("فیلم نامه نویسی پیشرفته", "فیلمنامه نویسی پیشرفته"),
       "نوشتن یک فیلم‌نامه کامل", needs=("screenwriting",)),
    _s("directing", "کارگردانی", _INT, ("کارگردانی",),
       "تبدیل متن به تصویر و هدایت صحنه", needs=("screenwriting",)),
    _s("video_editing", "تدوین با پریمیر", _BEG, ("پریمیر", "premiere", "تدوین"),
       "تدوین، صداگذاری و خروجی گرفتن از ویدئو", aliases=("ویرایش ویدئو", "تدوین فیلم")),
    _s("photography", "عکاسی", _BEG, ("عکاسی جامع", "عکاسی مقدماتی", "مبانی عکاسی"),
       "کنترل نور، کادر و تنظیمات دوربین", aliases=("عکاسی",)),
    _s("mobile_photography", "عکاسی با موبایل", _BEG, ("عکاسی با موبایل",),
       "گرفتن عکس خوب با گوشی"),
    _s("lightroom", "لایت‌روم", _INT, ("لایتروم", "lightroom"),
       "مدیریت و ویرایش حرفه‌ای عکس", needs=("photography",)),
    _s("retouch", "رتوش عکس", _INT, ("رتوش",),
       "رتوش چهره و اصلاح عکس", needs=("photography", "photoshop")),
    # ---------------------------------------------------------------------- art
    _s("drawing", "طراحی و نقاشی مقدماتی", _NONE,
       ("طراحی و نقاشی", "نقاشی مقدماتی", "نقاشی پایه"),
       "دیدن درست، خط و سایه", aliases=("طراحی نقاشی مقدماتی", "نقاشی")),
    _s("painting", "نقاشی", _INT, ("نقاشی متوسط",),
       "کار با رنگ و ترکیب‌بندی", needs=("drawing",)),
    _s("needlework", "سوزن‌دوزی", _BEG, ("سوزن دوزی",),
       "اجرای دوخت‌های تزیینی روی پارچه"),
    _s("bag_design", "طراحی کیف و کفش", _BEG, ("کیف و کفش",),
       "آشنایی با طراحی کیف و کفش"),
    # ------------------------------------------------------------------ fashion
    _s("pattern_basic", "الگو و دوخت پایه", _BEG,
       ("الگو و دوخت مقدماتی", "نازکدوزی", "نازک دوزی"),
       "کشیدن الگو و دوخت لباس‌های ساده",
       aliases=("الگو دوخت مقدماتی", "الگو و دوخت", "خیاطی"), excludes=("لباس شب",)),
    _s("heavy_sewing", "ضخیم‌دوزی", _INT, ("ضخیم دوزی",),
       "دوخت کت و پالتو", needs=("pattern_basic",)),
    _s("evening_wear", "دوخت لباس شب و عروس", _ADV, ("لباس شب", "لباس عروس"),
       "الگوسازی و دوخت لباس مجلسی", needs=("pattern_basic",)),
    _s("fashion_sketch", "اسکیس و راندو", _BEG, ("اسکیس و راندو", "اسکیس در طراحی لباس"),
       "کشیدن سریع ایده لباس روی کاغذ", aliases=("اسکیس",)),
    _s("fashion_design", "طراحی لباس", _INT,
       ("دوره جامع طراحی لباس", "طراحی لباس مقدماتی", "طراحی لباس پیشرفته"),
       "طراحی یک مجموعه لباس از ایده تا اجرا", aliases=("طراحی لباس", "طراح لباس", "مد و لباس")),
    _s("fashion_3d", "طراحی سه‌بعدی لباس", _INT,
       ("clo 3d", "مارولس", "marvelous"),
       "ساخت نمونه سه‌بعدی لباس پیش از دوخت", needs=("fashion_design",)),
    _s("tech_pack", "تک‌پک", _ADV, ("tech pach", "tech pack"),
       "تهیه مدارک فنی لباس برای تولید", needs=("fashion_design",)),
    # ----------------------------------------------------------------- business
    _s("mba", "مدیریت کسب‌وکار (MBA)", _INT, ("mba", "مدیریت عالی کسب و کار"),
       "دید یکپارچه به مالی، بازار، منابع انسانی و راهبرد"),
    _s("dba", "مدیریت راهبردی (DBA)", _ADV, ("dba", "مدیریت راهبردی کسب و کار"),
       "تصمیم‌گیری راهبردی برای مدیران باتجربه", needs=("mba",)),
    _s("goal_setting", "هدف‌گذاری با OKR", _BEG, ("okr", "هدفگذاری با مدل"),
       "تبدیل هدف سازمان به نتیجه قابل سنجش"),
    _s("marketing", "مدیریت بازاریابی", _BEG, ("مدیریت بازاریابی",),
       "شناخت بازار، مشتری و جایگاه محصول", excludes=("دیجیتال",),
       aliases=("بازاریابی", "مارکتینگ")),
    _s("digital_marketing", "بازاریابی دیجیتال", _INT,
       ("بازاریابی دیجیتال", "digital marketing"),
       "برنامه‌ریزی و سنجش کمپین آنلاین", needs=("marketing",),
       aliases=("دیجیتال مارکتینگ",)),
    _s("sales", "فروش", _BEG, ("مدیریت فروش", "تکنیک های فروش"),
       "اداره فرایند فروش و پیگیری مشتری", aliases=("فروشندگی", "فروش")),
    _s("branding", "مدیریت برند", _INT, ("مدیریت برند",),
       "ساختن و نگه‌داشتن هویت برند", needs=("marketing",), aliases=("برندینگ",)),
    _s("advertising", "مدیریت تبلیغات", _INT, ("مدیریت تبلیغات",),
       "انتخاب رسانه و ارزیابی تبلیغات", needs=("marketing",), aliases=("تبلیغات",)),
    _s("crm", "ارتباط با مشتری CRM", _INT, ("crm", "ارتباط با مشتری"),
       "نگهداری و پیگیری نظام‌مند مشتری", needs=("sales",)),
    _s("organizational_behavior", "رفتار سازمانی", _BEG, ("رفتار سازمانی",),
       "فهم رفتار افراد و تیم‌ها در سازمان"),
    _s("hr", "مدیریت منابع انسانی", _BEG, ("مدیریت منابع انسانی",),
       "جذب، ارزیابی و نگهداشت نیروی انسانی", excludes=("جامع",),
       aliases=("منابع انسانی", "hr")),
    _s("hr_comprehensive", "منابع انسانی جامع", _INT, ("جامع مدیریت منابع انسانی",),
       "پوشش کامل فرایندهای منابع انسانی", needs=("hr",)),
    _s("project_management", "کنترل پروژه با MS Project", _INT,
       ("ms project", "کنترل پروژه", "مدیریت پروژه"),
       "زمان‌بندی و کنترل پروژه", aliases=("برنامه ریزی پروژه",)),
    _s("quality", "مدیریت کیفیت ISO 9001", _INT, ("iso 9001", "مدیریت کیفیت"),
       "پیاده‌سازی نظام مدیریت کیفیت"),
    _s("negotiation", "مذاکره", _INT, ("مهارتهای مذاکره", "مهارت های مذاکره", "اصول مذاکره"),
       "آماده‌سازی و پیش بردن مذاکره", aliases=("مذاکره",)),
    _s("public_speaking", "فن بیان و سخنوری", _BEG, ("فن بیان و سخنوری",),
       "صدا، بدن و ساختار سخن در جمع",
       aliases=("فن بیان", "سخنرانی", "سخنوری", "ارائه در جمع")),
    _s("effective_dialogue", "گفتگوی اثربخش", _INT, ("گفتگوی اثربخش",),
       "هدایت گفتگوهای مهم", needs=("public_speaking",)),
    _s("speaking_for_managers", "سخنوری برای مدیران", _INT, ("سخنوری برای مدیران",),
       "بیان اثرگذار در نقش مدیر", needs=("public_speaking",)),
    _s("coaching", "کوچینگ", _BEG, ("کوچینگ سطح مقدماتی", "مدیر در نقش کوچ"),
       "گفتگوی کوچینگ و کمک به رشد دیگران", aliases=("کوچینگ", "کوچ")),
    _s("crypto", "تحلیل رمزارز", _BEG, ("رمز ارز", "رمز ارزها", "ارز دیجیتال"),
       "خواندن نمودار و شناخت ریسک بازار رمزارز", aliases=("کریپتو", "ترید", "بیت کوین")),
    _s("stocks", "سرمایه‌گذاری در بورس", _BEG, ("سرمایه گذاری در بورس", "بورس"),
       "شناخت بازار سرمایه و تحلیل سهام", aliases=("تحلیل تکنیکال", "سهام")),
    _s("instagram", "مدیریت اینستاگرام", _BEG, ("ادمین تخصصی اینستاگرام", "اینستاگرام"),
       "اداره حرفه‌ای یک صفحه کاری", aliases=("ادمینی", "ادمین اینستاگرام")),
    _s("short_video", "تولید محتوای ویدئویی", _BEG, ("کپ کات", "capcut"),
       "ساخت ویدئوی کوتاه برای شبکه‌های اجتماعی", aliases=("تولید محتوا",)),
)

SKILLS: dict[str, Skill] = {skill.id: skill for skill in _SKILLS}


_I = InterestArea

TRACKS: tuple[Track, ...] = (
    Track("backend", _I.PROGRAMMING, "برنامه‌نویسی",
          ("python", "web_basics", "django"),
          substitutes=(("python", ("cpp", "csharp", "java")),)),
    Track("ai", _I.ARTIFICIAL_INTELLIGENCE, "هوش مصنوعی",
          ("python", "machine_learning", "deep_learning")),
    Track("data", _I.ARTIFICIAL_INTELLIGENCE, "تحلیل داده و هوش تجاری",
          ("excel_basics", "power_bi", "python"),
          hints=("power bi", "powerbi", "هوش تجاری", "تحلیل داده", "داشبورد", "data analyst")),
    Track("website", _I.WEB_DESIGN, "طراحی سایت",
          ("web_basics", "wordpress", "seo")),
    Track("web_development", _I.WEB_DESIGN, "توسعه وب",
          ("web_basics", "javascript", "react", "django"),
          hints=("فرانت اند", "front end", "frontend", "بک اند", "backend", "react", "ری اکت",
                 "برنامه نویسی وب", "توسعه وب", "web development", "جنگو", "django")),
    Track("graphic", _I.GRAPHIC_DESIGN, "گرافیک",
          ("photoshop", "illustrator", "indesign", "typography"),
          bundles=("پکیج طراحی گرافیک",)),
    Track("digital_art", _I.GRAPHIC_DESIGN, "نقاشی دیجیتال و طراحی کاراکتر",
          ("character_design", "character_design_advanced"),
          hints=("کاراکتر", "نقاشی دیجیتال", "تصویرسازی", "character")),
    Track("accounting", _I.ACCOUNTING, "حسابداری",
          ("accounting_core", "accounting_software", "tax_accounting",
           "industrial_accounting", "audit"),
          electives=("accounting_excel", "payroll", "ai_accounting")),
    Track("architecture", _I.ARCHITECTURE, "نرم‌افزارهای معماری",
          ("drafting", "autocad", "sketchup", "revit", "three_d_max", "facade")),
    Track("interior", _I.ARCHITECTURE, "طراحی داخلی و دکوراسیون",
          ("interior_basic", "interior_intermediate", "interior_advanced"),
          hints=("دکوراسیون", "طراحی داخلی", "معماری داخلی", "interior")),
    Track("network", _I.NETWORKING, "شبکه",
          ("network_basics", "cisco", "linux", "windows_server")),
    Track("security", _I.SECURITY, "امنیت",
          ("network_basics", "linux", "security")),
    Track("film", _I.FILMMAKING, "فیلم‌سازی",
          ("screenwriting", "directing", "video_editing", "screenwriting_advanced")),
    Track("editing", _I.FILMMAKING, "تدوین و ویدئو",
          ("video_editing", "short_video", "photography"),
          hints=("تدوین", "ویرایش ویدئو", "پریمیر", "premiere", "editing")),
    Track("photography", _I.PHOTOGRAPHY, "عکاسی",
          ("photography", "lightroom", "retouch"),
          electives=("photoshop",),
          substitutes=(("photography", ("mobile_photography",)),)),
    Track("painting", _I.ART, "طراحی و نقاشی",
          ("drawing", "painting", "character_design")),
    Track("crafts", _I.ART, "هنرهای دستی",
          ("needlework", "bag_design"),
          hints=("سوزن دوزی", "کیف و کفش", "صنایع دستی")),
    Track("sewing", _I.FASHION, "الگو و دوخت",
          ("pattern_basic", "heavy_sewing", "evening_wear"),
          electives=("needlework",)),
    Track("fashion_design", _I.FASHION, "طراحی لباس",
          ("fashion_sketch", "fashion_design", "fashion_3d", "tech_pack"),
          hints=("طراحی لباس", "طراح لباس", "مد", "fashion")),
    Track("marketing", _I.BUSINESS, "بازاریابی و فروش",
          ("marketing", "digital_marketing", "sales", "branding", "advertising", "crm")),
    Track("human_resources", _I.BUSINESS, "منابع انسانی",
          ("organizational_behavior", "hr", "hr_comprehensive"),
          hints=("منابع انسانی", "human resources", "hr", "کارگزینی")),
    Track("general_management", _I.BUSINESS, "مدیریت کسب‌وکار",
          ("organizational_behavior", "mba", "dba"),
          electives=("goal_setting",),
          hints=("mba", "dba", "مدیریت کسب و کار", "مدیر شدن", "مدیریت سازمان")),
    Track("speaking", _I.BUSINESS, "فن بیان و ارتباط",
          ("public_speaking", "effective_dialogue", "negotiation"),
          electives=("speaking_for_managers",),
          hints=("فن بیان", "سخنرانی", "سخنوری", "ارائه", "مذاکره", "گفتگو", "public speaking")),
    Track("projects", _I.BUSINESS, "مدیریت پروژه و کیفیت",
          ("project_management", "quality"),
          hints=("مدیریت پروژه", "کنترل پروژه", "ms project", "iso")),
    Track("trading", _I.BUSINESS, "بازارهای مالی",
          ("stocks", "crypto"),
          hints=("بورس", "رمز ارز", "ارز دیجیتال", "ترید", "کریپتو", "سهام", "trading", "crypto")),
    Track("content", _I.BUSINESS, "تولید محتوا و شبکه‌های اجتماعی",
          ("instagram", "short_video", "mobile_photography"),
          hints=("اینستاگرام", "تولید محتوا", "ادمینی", "ادمین", "instagram")),
    Track("coaching", _I.BUSINESS, "کوچینگ",
          ("coaching", "effective_dialogue"),
          hints=("کوچینگ", "کوچ", "coaching")),
)


def tracks_for(interest: InterestArea) -> tuple[Track, ...]:
    return tuple(track for track in TRACKS if track.interest == interest)


def _interests_by_skill() -> dict[str, frozenset[InterestArea]]:
    found: dict[str, set[InterestArea]] = {}
    for track in TRACKS:
        linked = [*track.targets, *track.electives]
        linked += [alt for _, options in track.substitutes for alt in options]
        for skill_id in linked:
            found.setdefault(skill_id, set()).add(track.interest)
    return {key: frozenset(value) for key, value in found.items()}


SKILL_INTERESTS: dict[str, frozenset[InterestArea]] = _interests_by_skill()


@lru_cache(maxsize=1024)
def neighbours(skill_ids: tuple[str, ...]) -> frozenset[str]:
    """Skills sharing a track with any of the given ones, themselves included."""
    found = set(skill_ids)
    for track in TRACKS:
        linked = {*track.targets, *track.electives}
        if linked & set(skill_ids):
            found |= linked
    return frozenset(found)


# ------------------------------------------------------------------- matching


def match_key(text: str | None) -> str:
    """Fold text for term matching: normalised, lower-cased, half-spaces opened.

    «برنامه‌نویسی» and «برنامه نویسی» are the same word typed two ways, and the
    institute's titles mix both. Bracket spacing is folded as well.
    """
    folded = normalize(text, keep_newlines=False).replace(ZWNJ, " ").casefold()
    folded = re.sub(r"\s*([()])\s*", r" \1", folded)
    return re.sub(r"\s+", " ", folded).strip()


@lru_cache(maxsize=4096)
def _folded_terms(terms: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(match_key(term) for term in terms)


def any_term(haystack: str, terms: tuple[str, ...]) -> bool:
    """Whether a folded haystack contains any of the terms as whole words."""
    return any(contains_term(haystack, term) for term in _folded_terms(terms))


@lru_cache(maxsize=4096)
def skills_taught(title: str) -> frozenset[str]:
    """Skills a course teaches, judged by its title alone."""
    key = match_key(title)
    return frozenset(
        skill.id
        for skill in _SKILLS
        if any_term(key, skill.titles)
        and not (skill.excludes and any_term(key, skill.excludes))
    )


def skill_spans(key: str) -> list[tuple[str, int, int]]:
    """Skills named in already folded text, with the position of each mention.

    A longer phrase claims its words, so «دیجیتال مارکتینگ» is digital marketing
    and not also marketing, and «machine learning» is not a stray "learning".
    """
    matches: list[tuple[int, int, int, str]] = []
    for order, skill in enumerate(_SKILLS):
        for term in _folded_terms((*skill.titles, *skill.aliases)):
            start = key.find(term)
            while start != -1:
                end = start + len(term)
                if contains_term(key[max(0, start - 1) : end + 1], term):
                    matches.append((-len(term), start, order, skill.id))
                start = key.find(term, start + 1)

    claimed: list[tuple[int, int]] = []
    found: list[tuple[str, int, int]] = []
    for negative_length, start, _order, skill_id in sorted(matches):
        end = start - negative_length
        if any(s <= start and end <= e for s, e in claimed):
            continue
        claimed.append((start, end))
        found.append((skill_id, start, end))
    return sorted(found, key=lambda item: item[1])


def skills_mentioned(text: str) -> list[str]:
    """Skills named in running text, in order of appearance."""
    return list(dict.fromkeys(skill_id for skill_id, _, _ in skill_spans(match_key(text))))


#: Lines that the extractor filed under "prerequisites" but that describe the
#: audience or the page layout.
_NOT_A_REQUIREMENT = re.compile(
    r"^(?:دانشجوی|فارغ|علاقه ?مند|افراد|صاحبان|هنرجویان|مهندسان|دارندگان|سرفصل|ورود به|کسب "
    r"|نحوه|تنظیمات|نصب|تعریف|بررسی|معرفی|مفهوم|انواع|پیدا کردن|بدست|دسته بندی)"
)

#: More lines than this means the extractor ran on into the syllabus. Real
#: prerequisite lists on the site are one to four lines, and come first.
_MAX_REQUIREMENT_LINES = 6


def published_requirements(course: "Course") -> list[frozenset[str]]:
    """Parse a course's published prerequisites into skill requirements.

    Each item is a set of alternatives, any one of which is enough: «وردپرس یا
    وب دیزاین یک» asks for one of the two. Text that names no known skill is
    ignored rather than guessed at.
    """
    if course.has_prerequisites is False:
        return []
    taught = skills_taught(course.title_fa)
    requirements: list[frozenset[str]] = []
    lines = list(course.prerequisites or [])
    if len(lines) > _MAX_REQUIREMENT_LINES:
        lines = lines[:2]
    for line in lines:
        key = match_key(line)
        # A long line is a paragraph of description, not a requirement.
        if not key or len(key) > 160 or _NOT_A_REQUIREMENT.match(key):
            continue
        mentioned = [s for s in skills_mentioned(key) if s not in taught]
        if not mentioned:
            continue
        if " یا " in key or "/" in key:
            groups = [frozenset(mentioned)]
        else:
            groups = [frozenset({skill_id}) for skill_id in mentioned]
        requirements.extend(group for group in groups if group not in requirements)
    return requirements


@lru_cache(maxsize=512)
def ancestors(skill_id: str) -> frozenset[str]:
    """Every skill that ``skill_id`` builds on, directly or not."""
    found: set[str] = set()
    stack = list(SKILLS[skill_id].needs)
    while stack:
        current = stack.pop()
        if current not in found:
            found.add(current)
            stack.extend(SKILLS[current].needs)
    return frozenset(found)


def validate_curriculum() -> list[str]:
    """Structural problems in the hand-written graph. Run by a test."""
    problems: list[str] = []
    for skill in _SKILLS:
        problems += [f"{skill.id}: unknown need {n}" for n in skill.needs if n not in SKILLS]
    if problems:
        return problems
    for skill in _SKILLS:
        if skill.id in ancestors(skill.id):
            problems.append(f"{skill.id}: depends on itself")
    for track in TRACKS:
        linked = [*track.targets, *track.electives]
        linked += [s for key, options in track.substitutes for s in (key, *options)]
        problems += [f"{track.id}: unknown skill {s}" for s in linked if s not in SKILLS]
        for position, target in enumerate(track.targets):
            later = set(track.targets[position + 1 :])
            clash = later & ancestors(target)
            if clash:
                problems.append(f"{track.id}: {target} is listed before {sorted(clash)}")
    if len(SKILLS) != len(_SKILLS):
        problems.append("duplicate skill id")
    return problems


# ----------------------------------------------------------------- languages

#: Language -> wordings that name it, in titles and in a visitor's text.
LANGUAGES: dict[str, tuple[str, ...]] = {
    "انگلیسی": ("انگلیسی", "english", "ielts", "آیلتس", "تافل", "toefl"),
    "آلمانی": ("آلمانی", "german", "deutsch"),
    "فرانسه": ("زبان فرانسه", "فرانسوی", "french"),
    "ترکی": ("ترکی", "turkish"),
    "عربی": ("عربی", "arabic"),
    "اسپانیایی": ("اسپانیایی", "spanish"),
    "ایتالیایی": ("ایتالیایی", "italian"),
    "روسی": ("زبان روسی", "russian"),
}

_CEFR_TITLE = re.compile(r"(?<![a-z0-9])([abc][12])(?:\.(\d))?")


def cefr_rung(title: str) -> tuple[str, int] | None:
    """The CEFR level a language course title states: «A1.2» -> ``("A1", 2)``."""
    key = match_key(title)
    if not any(any_term(key, terms) for terms in LANGUAGES.values()):
        return None
    found = _CEFR_TITLE.search(key)
    return (found.group(1).upper(), int(found.group(2) or 0)) if found else None


# -------------------------------------------------------- non-course products

_NOT_A_COURSE = ("کتاب", "پیش پرداخت")
_CHILD_TERMS = ("کودکان", "کودک", "نوجوانان", "نوجوان", "kids", "خردسالان")


@lru_cache(maxsize=4096)
def is_course_product(title: str) -> bool:
    """False for books and deposits, which the shop lists next to courses."""
    return not match_key(title).startswith(_NOT_A_COURSE)


@lru_cache(maxsize=4096)
def is_for_minors(title: str) -> bool:
    """Whether the title itself says the course is for children or teenagers."""
    return any_term(match_key(title), _CHILD_TERMS)


# ------------------------------------------------------------------ objectives

_OBJECTIVE_NOISE = re.compile(
    r"^(?:های? |سرفصل|شامل|مهارت(?:‌| )?های کسب|کسب توانایی|اطلاعات دوره|مدت دوره|دوره |crack)", re.I
)
_LEADING_SYMBOLS = re.compile(r"^[^\w؀-ۿ(\"]+")
_LATIN_LETTER = re.compile(r"[A-Za-z]")
_PERSIAN_LETTER = re.compile(r"[؀-ۿ]")
_CODE_TOKEN = re.compile(r"\b[a-z_]+\b")


def _is_syllabus_detail(text: str) -> bool:
    """A syllabus heading too technical or too English to read as an outcome.

    «بررسی print در نسخه 2 و 3» and «Installing Django» are real lines from
    course pages, but they describe a lesson, not what a student can do after.
    """
    latin = len(_LATIN_LETTER.findall(text))
    persian = len(_PERSIAN_LETTER.findall(text))
    if latin > persian:
        return True
    # Lowercase identifiers are code: print, raw_input, globals.
    return text.startswith("بررسی") and bool(_CODE_TOKEN.search(text))


def published_outcomes(course: "Course", limit: int = 4) -> list[str]:
    """Learning objectives exactly as the institute published them, minus noise.

    Returns an empty list when the page has none. Nothing is paraphrased or
    filled in, because a promised outcome is something a student acts on.
    """
    title = match_key(course.title_fa)
    found: list[str] = []
    for raw in course.learning_objectives or []:
        text = _LEADING_SYMBOLS.sub("", normalize(raw, keep_newlines=False)).strip(" .:-,")
        key = match_key(text)
        if (
            not 12 <= len(text) <= 110
            or _OBJECTIVE_NOISE.match(text)
            or "crack" in key
            or _is_syllabus_detail(text)
        ):
            continue
        if key in title or title in key or text in found:
            continue
        found.append(text)
        if len(found) >= limit:
            break
    return found
