import os, io, json, threading, queue, re, sys
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser, simpledialog

try:
    from PIL import Image, ImageOps, ImageTk, ImageDraw, ImageFont
except ImportError:
    Image = ImageOps = ImageTk = ImageDraw = ImageFont = None

APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
PRESET_FILE = APP_DIR / 'presets.json'
SUPPORTED = {'.jpg', '.jpeg', '.png', '.webp'}
RATIOS = {'原始比例': None, '1:1 正方形': (1, 1), '3:4 竖版': (3, 4), '4:3 横版': (4, 3), '16:9 宽屏': (16, 9), '9:16 竖屏': (9, 16)}
DEFAULT_PRESETS = {
    '淘宝/天猫主图（方形）': {'width': '1200', 'height': '1200', 'ratio': '1:1 正方形', 'crop_mode': 'contain', 'white_bg': True, 'ai_bg': False, 'quality': '90', 'format': 'JPG'},
    '京东商品图（方形）': {'width': '1200', 'height': '1200', 'ratio': '1:1 正方形', 'crop_mode': 'contain', 'white_bg': True, 'ai_bg': False, 'quality': '90', 'format': 'JPG'},
    '拼多多商品图（方形）': {'width': '800', 'height': '800', 'ratio': '1:1 正方形', 'crop_mode': 'contain', 'white_bg': True, 'ai_bg': False, 'quality': '88', 'format': 'JPG'},
    '自定义': {'width': '1200', 'height': '1200', 'ratio': '原始比例', 'crop_mode': 'contain', 'white_bg': True, 'ai_bg': False, 'quality': '90', 'format': 'JPG'}
}

def load_presets():
    data = dict(DEFAULT_PRESETS)
    try:
        if PRESET_FILE.exists():
            saved = json.loads(PRESET_FILE.read_text(encoding='utf-8'))
            if isinstance(saved, dict): data.update(saved)
    except Exception:
        pass
    return data

def save_presets(data):
    PRESET_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')

def remove_background_rgba(im):
    """Optional AI segmentation. Requires: pip install rembg onnxruntime."""
    try:
        from rembg import remove
    except ImportError as exc:
        raise RuntimeError('尚未安装 AI 抠图组件。请运行“安装AI抠图组件.bat”，并确保网络和磁盘空间充足。') from exc
    buf = io.BytesIO()
    im.convert('RGBA').save(buf, format='PNG')
    result = remove(buf.getvalue())
    return Image.open(io.BytesIO(result)).convert('RGBA')

def crop_to_ratio(im, ratio):
    if not ratio: return im
    rw, rh = ratio
    target = rw / rh
    w, h = im.size
    current = w / h
    if current > target:
        nw = int(h * target)
        left = (w - nw) // 2
        return im.crop((left, 0, left + nw, h))
    nh = int(w / target)
    top = (h - nh) // 2
    return im.crop((0, top, w, top + nh))

def transform_image(source, cfg):
    with Image.open(source) as original:
        im = ImageOps.exif_transpose(original).copy()
    if cfg['ai_bg']:
        im = remove_background_rgba(im)
    if cfg['crop_mode'] == 'crop' and cfg['ratio']:
        im = crop_to_ratio(im, cfg['ratio'])
    w, h = cfg['width'], cfg['height']
    # Keep the selected ratio while fitting the requested maximum canvas bounds.
    if cfg['ratio']:
        rw, rh = cfg['ratio']
        scale = min(w / rw, h / rh)
        w, h = max(1, round(rw * scale)), max(1, round(rh * scale))
    if cfg['resize']:
        if cfg['crop_mode'] == 'contain':
            im.thumbnail((w, h), Image.Resampling.LANCZOS)
            canvas = Image.new('RGBA', (w, h), (255,255,255,0))
            rgba = im.convert('RGBA')
            canvas.alpha_composite(rgba, ((w-rgba.width)//2, (h-rgba.height)//2))
            im = canvas
        else:
            im = ImageOps.fit(im, (w, h), method=Image.Resampling.LANCZOS, centering=(0.5,0.5))
    if cfg['white_bg']:
        rgba = im.convert('RGBA')
        bg = Image.new('RGBA', rgba.size, cfg['bg_color'])
        bg.alpha_composite(rgba)
        im = bg.convert('RGB')
    fmt = cfg['format']
    if fmt == '原格式':
        ext = Path(source).suffix.lower()
        if ext not in SUPPORTED: ext = '.jpg'
    else:
        ext = {'JPG':'.jpg', 'PNG':'.png', 'WEBP':'.webp'}[fmt]
    if ext in ('.jpg','.jpeg'):
        if im.mode not in ('RGB','L'): im=im.convert('RGB')
        save={'quality':cfg['quality'],'optimize':True}
    elif ext == '.webp':
        if im.mode not in ('RGB','RGBA'): im=im.convert('RGBA')
        save={'quality':cfg['quality'],'method':6}
    else:
        save={'optimize':True}
    return im, ext, save

def _load_font(size):
    candidates = [
        r'C:\Windows\Fonts\msyh.ttc',
        r'C:\Windows\Fonts\simhei.ttf',
        r'C:\Windows\Fonts\simsun.ttc',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    ]
    for path in candidates:
        try:
            if Path(path).exists():
                return ImageFont.truetype(path, size=size)
        except Exception:
            pass
    return ImageFont.load_default()

def _safe_name(value):
    value = re.sub(r'[\\/:*?"<>|]+', '_', value).strip(' ._')
    return value or '商品图'

def create_layout_variants(product, output_dir, stem, cfg):
    """Create three deterministic template layouts; this is not generative AI."""
    layouts = [
        ('方形主图_1比1', 1200, 1200, 0.70),
        ('竖版展示_3比4', 1200, 1600, 0.68),
        ('横版海报_16比9', 1600, 900, 0.58),
    ]
    bg = cfg['layout_bg']
    title = cfg['layout_title']
    subtitle = cfg['layout_subtitle']
    rgba_product = product.convert('RGBA')
    for folder, width, height, product_ratio in layouts:
        canvas = Image.new('RGB', (width, height), bg)
        draw = ImageDraw.Draw(canvas)
        # A subtle inset panel gives the product a clean, consistent presentation.
        margin = int(min(width, height) * 0.045)
        panel = (margin, margin, width-margin, height-margin)
        draw.rounded_rectangle(panel, radius=max(12, margin//2), fill='#FFFFFF')
        inner_w = width - 2*margin
        inner_h = height - 2*margin
        top_text = int(inner_h * (0.20 if title or subtitle else 0.08))
        product_area_h = int(inner_h * product_ratio)
        max_w = int(inner_w * 0.82)
        max_h = max(1, min(product_area_h, inner_h-top_text-int(inner_h*0.06)))
        item = rgba_product.copy()
        item.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
        px = (width-item.width)//2
        py = margin + top_text + max(0, (max_h-item.height)//2)
        # Composite transparent products over the white panel; opaque source backgrounds remain intact.
        canvas_rgba = canvas.convert('RGBA')
        canvas_rgba.alpha_composite(item, (px, py))
        canvas = canvas_rgba.convert('RGB')
        draw = ImageDraw.Draw(canvas)
        if title:
            f = _load_font(max(22, int(width*0.040)))
            bbox = draw.textbbox((0,0), title, font=f)
            tw = bbox[2]-bbox[0]
            draw.text(((width-tw)//2, margin+int(inner_h*0.055)), title, fill='#20242A', font=f)
        if subtitle:
            f2 = _load_font(max(14, int(width*0.020)))
            bbox = draw.textbbox((0,0), subtitle, font=f2)
            tw = bbox[2]-bbox[0]
            y = margin+int(inner_h*(0.125 if title else 0.075))
            draw.text(((width-tw)//2, y), subtitle, fill='#667085', font=f2)
        folder_path = Path(output_dir) / '智能排版输出' / folder
        folder_path.mkdir(parents=True, exist_ok=True)
        dest = folder_path / f'{stem}.jpg'
        n = 1
        while dest.exists():
            dest = folder_path / f'{stem}_{n}.jpg'
            n += 1
        canvas.save(dest, 'JPEG', quality=92, optimize=True)

class ImageBatchPro:
    def __init__(self, root):
        self.root=root; root.title('ImageBatch Pro V4.0 - 电商图片工作站'); root.geometry('1260x850'); root.minsize(1080,740)
        self.files=[]; self.output_dir=''; self.events=queue.Queue(); self.running=False
        self.pause_event=threading.Event(); self.pause_event.set(); self.cancel_event=threading.Event()
        self.thumb_refs={}; self.before_photo=self.after_photo=None; self.presets=load_presets()
        self._style(); self._build(); root.after(100,self._poll)

    def _style(self):
        s=ttk.Style()
        try:s.theme_use('vista')
        except tk.TclError:pass
        s.configure('Title.TLabel',font=('Microsoft YaHei UI',20,'bold'))
        s.configure('Sub.TLabel',foreground='#667085',font=('Microsoft YaHei UI',9))
        s.configure('TLabelframe.Label',font=('Microsoft YaHei UI',10,'bold'))
        s.configure('Treeview',rowheight=58,font=('Microsoft YaHei UI',9))
        s.configure('Treeview.Heading',font=('Microsoft YaHei UI',9,'bold'))
        s.configure('Accent.TButton',font=('Microsoft YaHei UI',10,'bold'),padding=8)

    def _build(self):
        main=ttk.Frame(self.root,padding=14); main.pack(fill='both',expand=True)
        head=ttk.Frame(main); head.pack(fill='x',pady=(0,10))
        ttk.Label(head,text='ImageBatch Pro',style='Title.TLabel').pack(anchor='w')
        ttk.Label(head,text='V4.0 电商设计工作站  ·  批处理 / 智能模板排版 / 平台预设',style='Sub.TLabel').pack(anchor='w')
        bar=ttk.Frame(main); bar.pack(fill='x',pady=(0,8))
        for label,cmd in [('＋ 添加图片',self.add_files),('▣ 添加文件夹',self.add_folder),('移除选中',self.remove_selected),('清空列表',self.clear_files)]: ttk.Button(bar,text=label,command=cmd).pack(side='left',padx=(0,6))
        self.count=ttk.Label(bar,text='0 张图片'); self.count.pack(side='right')
        pan=ttk.Panedwindow(main,orient='horizontal'); pan.pack(fill='both',expand=True)
        left=ttk.Frame(pan); right=ttk.Frame(pan,width=430); pan.add(left,weight=3); pan.add(right,weight=2)
        lf=ttk.LabelFrame(left,text='图片队列（选择图片查看效果）',padding=8); lf.pack(fill='both',expand=True)
        cols=('name','dims','format','size'); self.tree=ttk.Treeview(lf,columns=cols,show='tree headings',selectmode='extended')
        self.tree.heading('#0',text='预览'); self.tree.column('#0',width=70,stretch=False,anchor='center')
        for c,t,w in [('name','文件名',240),('dims','尺寸',100),('format','格式',75),('size','大小',85)]:self.tree.heading(c,text=t);self.tree.column(c,width=w,anchor='w')
        sy=ttk.Scrollbar(lf,orient='vertical',command=self.tree.yview);self.tree.configure(yscrollcommand=sy.set)
        self.tree.pack(side='left',fill='both',expand=True);sy.pack(side='right',fill='y');self.tree.bind('<<TreeviewSelect>>',self.show_preview);self.tree.bind('<Delete>',lambda e:self.remove_selected())
        self.drop_hint=ttk.Label(left,text='可将图片/文件夹拖入窗口（需安装可选拖拽组件）；也可使用上方导入按钮。',style='Sub.TLabel');self.drop_hint.pack(anchor='w',pady=(5,0));self._enable_dnd()
        pv=ttk.LabelFrame(right,text='处理前后预览',padding=8);pv.pack(fill='x',pady=(0,8))
        row=ttk.Frame(pv);row.pack(fill='x')
        self.before=ttk.Label(row,text='原图\n选择左侧图片',anchor='center',justify='center');self.after=ttk.Label(row,text='处理效果\n选择左侧图片',anchor='center',justify='center')
        self.before.pack(side='left',fill='both',expand=True,padx=4);self.after.pack(side='left',fill='both',expand=True,padx=4)
        self.preview_info=ttk.Label(pv,text='预览使用当前设置；AI抠图需要额外安装组件。',style='Sub.TLabel',wraplength=390);self.preview_info.pack(anchor='w',pady=4)
        ttk.Button(pv,text='刷新预览',command=self.show_preview).pack(anchor='e')
        settings=ttk.LabelFrame(right,text='电商处理参数',padding=9);settings.pack(fill='x',pady=(0,8))
        pr=ttk.Frame(settings);pr.pack(fill='x',pady=3);ttk.Label(pr,text='平台预设').pack(side='left')
        self.preset_var=tk.StringVar(value='淘宝/天猫主图（方形）');self.preset_box=ttk.Combobox(pr,textvariable=self.preset_var,values=list(self.presets),state='readonly',width=23);self.preset_box.pack(side='left',padx=6);self.preset_box.bind('<<ComboboxSelected>>',self.apply_preset)
        ttk.Button(pr,text='保存当前预设',command=self.save_current_preset).pack(side='left',padx=4)
        layout_box=ttk.LabelFrame(settings,text='智能商品图排版（模板输出，不调用生成式AI）',padding=7);layout_box.pack(fill='x',pady=(6,2))
        self.layout_enabled=tk.BooleanVar(value=False);ttk.Checkbutton(layout_box,text='额外生成三种版式（1:1 / 3:4 / 16:9）',variable=self.layout_enabled).pack(anchor='w')
        lr=ttk.Frame(layout_box);lr.pack(fill='x',pady=2);ttk.Label(lr,text='主标题').pack(side='left');self.layout_title=tk.StringVar(value='匠心品质 · 精致之选');ttk.Entry(lr,textvariable=self.layout_title,width=25).pack(side='left',padx=4,fill='x',expand=True)
        lr=ttk.Frame(layout_box);lr.pack(fill='x',pady=2);ttk.Label(lr,text='副标题').pack(side='left');self.layout_subtitle=tk.StringVar(value='为每一份精彩，提供可靠存储');ttk.Entry(lr,textvariable=self.layout_subtitle,width=25).pack(side='left',padx=4,fill='x',expand=True)
        lr=ttk.Frame(layout_box);lr.pack(fill='x',pady=2);ttk.Label(lr,text='外层背景色').pack(side='left');self.layout_bg=tk.StringVar(value='#EAF0F6');ttk.Entry(lr,textvariable=self.layout_bg,width=10).pack(side='left',padx=4);ttk.Label(lr,text='输出到“智能排版输出”子目录').pack(side='left',padx=6)
        r=ttk.Frame(settings);r.pack(fill='x',pady=3)
        self.resize=tk.BooleanVar(value=True);ttk.Checkbutton(r,text='调整尺寸',variable=self.resize).pack(side='left')
        self.width=tk.StringVar(value='1200');self.height=tk.StringVar(value='1200')
        ttk.Label(r,text='宽').pack(side='left',padx=(8,2));ttk.Entry(r,textvariable=self.width,width=6).pack(side='left');ttk.Label(r,text='高').pack(side='left',padx=(7,2));ttk.Entry(r,textvariable=self.height,width=6).pack(side='left')
        r=ttk.Frame(settings);r.pack(fill='x',pady=3);ttk.Label(r,text='画面比例').pack(side='left')
        self.ratio_var=tk.StringVar(value='1:1 正方形');ttk.Combobox(r,textvariable=self.ratio_var,values=list(RATIOS),state='readonly',width=16).pack(side='left',padx=6)
        self.crop_mode=tk.StringVar(value='contain');ttk.Radiobutton(r,text='留白适配',variable=self.crop_mode,value='contain').pack(side='left',padx=3);ttk.Radiobutton(r,text='居中裁切',variable=self.crop_mode,value='crop').pack(side='left',padx=3)
        self.white=tk.BooleanVar(value=True);ttk.Checkbutton(settings,text='白色背景合成（透明区域变白）',variable=self.white).pack(anchor='w',pady=2)
        self.ai_bg=tk.BooleanVar(value=False);ttk.Checkbutton(settings,text='AI智能去背景（需安装可选组件）',variable=self.ai_bg).pack(anchor='w',pady=2)
        r=ttk.Frame(settings);r.pack(fill='x',pady=3);ttk.Label(r,text='背景颜色').pack(side='left');self.bg_color=tk.StringVar(value='#FFFFFF');ttk.Entry(r,textvariable=self.bg_color,width=10).pack(side='left',padx=5);ttk.Button(r,text='选择颜色',command=self.pick_color).pack(side='left')
        r=ttk.Frame(settings);r.pack(fill='x',pady=3);ttk.Label(r,text='输出格式').pack(side='left');self.out_format=tk.StringVar(value='JPG');ttk.Combobox(r,textvariable=self.out_format,values=['JPG','PNG','WEBP','原格式'],state='readonly',width=10).pack(side='left',padx=6);ttk.Label(r,text='质量').pack(side='left');self.quality=tk.StringVar(value='90');ttk.Entry(r,textvariable=self.quality,width=5).pack(side='left',padx=5)
        ttk.Separator(settings).pack(fill='x',pady=6)
        self.rename=tk.BooleanVar(value=True);ttk.Checkbutton(settings,text='批量重命名',variable=self.rename).pack(anchor='w')
        r=ttk.Frame(settings);r.pack(fill='x',pady=3);self.prefix=tk.StringVar(value='商品图');self.start=tk.StringVar(value='1');self.digits=tk.StringVar(value='3')
        ttk.Label(r,text='前缀').pack(side='left');ttk.Entry(r,textvariable=self.prefix,width=10).pack(side='left',padx=4);ttk.Label(r,text='起始编号').pack(side='left');ttk.Entry(r,textvariable=self.start,width=5).pack(side='left',padx=4);ttk.Label(r,text='位数').pack(side='left');ttk.Entry(r,textvariable=self.digits,width=4).pack(side='left',padx=4)
        out=ttk.LabelFrame(right,text='输出位置',padding=8);out.pack(fill='x',pady=(0,8));self.out_label=ttk.Label(out,text='默认：首张图片目录 / ImageBatch_Output',style='Sub.TLabel',wraplength=390);self.out_label.pack(fill='x',pady=(0,4));ttk.Button(out,text='选择输出文件夹',command=self.choose_output).pack(anchor='e')
        actions=ttk.Frame(right);actions.pack(fill='x');self.start_btn=ttk.Button(actions,text='开始批量处理',style='Accent.TButton',command=self.start);self.start_btn.pack(side='left',fill='x',expand=True,padx=(0,4));self.pause_btn=ttk.Button(actions,text='暂停',command=self.toggle_pause,state='disabled');self.pause_btn.pack(side='left',padx=3);self.cancel_btn=ttk.Button(actions,text='取消',command=self.cancel,state='disabled');self.cancel_btn.pack(side='left',padx=3)
        bottom=ttk.LabelFrame(main,text='任务进度与日志',padding=8);bottom.pack(fill='x',pady=(9,0));self.progress=ttk.Progressbar(bottom,maximum=100);self.progress.pack(fill='x');self.status=ttk.Label(bottom,text='准备就绪 · 原图不会被修改',style='Sub.TLabel');self.status.pack(anchor='w',pady=4);self.log=tk.Text(bottom,height=5,wrap='word',font=('Consolas',9),state='disabled');self.log.pack(fill='x')
        self._log('V4.0 已就绪。智能排版为本地模板合成，不是生成式AI；AI抠图仍为可选组件。')

    def _enable_dnd(self):
        try:
            from tkinterdnd2 import DND_FILES
            self.root.drop_target_register(DND_FILES);self.root.dnd_bind('<<Drop>>',self._on_drop);self.drop_hint.config(text='拖拽导入已启用：可将图片或文件夹拖入窗口。')
        except Exception:pass
    def _on_drop(self,event):
        try:
            paths=self.root.tk.splitlist(event.data);expanded=[]
            for raw in paths:
                p=Path(raw)
                if p.is_dir():expanded.extend(str(x) for x in p.rglob('*') if x.is_file() and x.suffix.lower() in SUPPORTED)
                else:expanded.append(str(p))
            self.add_paths(expanded)
        except Exception as e:self._log(f'拖拽导入失败：{e}')
    def _log(self,msg):self.log.configure(state='normal');self.log.insert('end',msg+'\n');self.log.see('end');self.log.configure(state='disabled')
    def add_files(self):self.add_paths(filedialog.askopenfilenames(title='选择图片',filetypes=[('支持的图片','*.jpg *.jpeg *.png *.webp')]))
    def add_folder(self):
        d=filedialog.askdirectory(title='选择图片文件夹')
        if d:self.add_paths(sorted(str(p) for p in Path(d).rglob('*') if p.is_file() and p.suffix.lower() in SUPPORTED))
    def add_paths(self,paths):
        known={str(Path(p).resolve()) for p in self.files}
        for raw in paths:
            p=Path(raw)
            if not p.is_file() or p.suffix.lower() not in SUPPORTED or str(p.resolve()) in known:continue
            try:
                with Image.open(p) as im:
                    dims=f'{im.width}×{im.height}';fmt=(im.format or p.suffix[1:]).upper();thumb=ImageOps.contain(im.convert('RGBA'),(46,46));tile=Image.new('RGBA',(52,52),'#f0f2f5');tile.alpha_composite(thumb,((52-thumb.width)//2,(52-thumb.height)//2));photo=ImageTk.PhotoImage(tile)
                iid=str(len(self.files));self.files.append(str(p));self.thumb_refs[iid]=photo;size=p.stat().st_size;sz=f'{size/1024:.0f} KB' if size<1048576 else f'{size/1048576:.2f} MB';self.tree.insert('','end',iid=iid,image=photo,values=(p.name,dims,fmt,sz));known.add(str(p.resolve()))
            except Exception as e:self._log(f'无法读取 {p.name}：{e}')
        self.count.config(text=f'{len(self.files)} 张图片')
    def remove_selected(self):
        if self.running:return
        selected=self.tree.selection()
        if not selected:return
        remove={self.tree.item(i,'values')[0] for i in selected};self.files=[p for p in self.files if Path(p).name not in remove];self.tree.delete(*self.tree.get_children());self.thumb_refs.clear();old=self.files[:];self.files=[];self.add_paths(old)
    def clear_files(self):
        if self.running:return
        self.files=[];self.tree.delete(*self.tree.get_children());self.thumb_refs.clear();self.count.config(text='0 张图片');self.before.config(image='',text='原图\n选择图片');self.after.config(image='',text='处理效果\n选择图片')
    def choose_output(self):
        d=filedialog.askdirectory(title='选择输出文件夹')
        if d:self.output_dir=d;self.out_label.config(text=d)
    def pick_color(self):
        c=colorchooser.askcolor(self.bg_color.get(),title='选择背景颜色')
        if c and c[1]:self.bg_color.set(c[1])
    def _get_cfg(self,preview=False):
        if not self.files and not preview:raise ValueError('请先添加图片。')
        try:w,h=int(self.width.get()),int(self.height.get());q=int(self.quality.get());start=int(self.start.get());digits=int(self.digits.get())
        except ValueError:raise ValueError('宽高、质量、编号必须填写有效整数。')
        if self.resize.get() and not (1<=w<=20000 and 1<=h<=20000):raise ValueError('宽高范围为 1-20000。')
        if not 1<=q<=100:raise ValueError('质量范围为 1-100。')
        if start<0 or not 1<=digits<=10:raise ValueError('起始编号需≥0，编号位数需为1-10。')
        color=self.bg_color.get().strip()
        if len(color)!=7 or not color.startswith('#'):
            raise ValueError('背景颜色请使用 #RRGGBB 格式。')
        try:int(color[1:],16)
        except ValueError:raise ValueError('背景颜色格式无效。')
        layout_color=self.layout_bg.get().strip()
        if len(layout_color)!=7 or not layout_color.startswith('#'):
            raise ValueError('排版背景色请使用 #RRGGBB 格式。')
        try:int(layout_color[1:],16)
        except ValueError:raise ValueError('排版背景色格式无效。')
        ratio=RATIOS[self.ratio_var.get()]
        return {'resize':self.resize.get(),'width':w,'height':h,'ratio':ratio,'crop_mode':self.crop_mode.get(),'white_bg':self.white.get(),'ai_bg':self.ai_bg.get(),'bg_color':color,'quality':q,'format':self.out_format.get(),'rename':self.rename.get(),'prefix':self.prefix.get().strip() or '图片','start':start,'digits':digits,'layout_enabled':self.layout_enabled.get(),'layout_title':self.layout_title.get().strip(),'layout_subtitle':self.layout_subtitle.get().strip(),'layout_bg':self.layout_bg.get().strip()}
    def _selected(self):
        sel=self.tree.selection()
        if not sel:return None
        idx=self.tree.index(sel[0]);return self.files[idx] if idx<len(self.files) else None
    def _photo(self,im):
        im=im.convert('RGBA');im.thumbnail((170,170),Image.Resampling.LANCZOS);bg=Image.new('RGBA',(180,180),'#f0f2f5');bg.alpha_composite(im,((180-im.width)//2,(180-im.height)//2));return ImageTk.PhotoImage(bg)
    def show_preview(self,event=None):
        path=self._selected()
        if not path:return
        try:
            cfg=self._get_cfg(preview=True)
            with Image.open(path) as src:before=ImageOps.exif_transpose(src).copy()
            after,ext,_=transform_image(path,cfg);self.before_photo=self._photo(before);self.after_photo=self._photo(after);self.before.config(image=self.before_photo,text='');self.after.config(image=self.after_photo,text='');self.preview_info.config(text=f'{Path(path).name} | {before.width}×{before.height} → {after.width}×{after.height} | {ext.upper()}')
        except Exception as e:self.preview_info.config(text=f'预览失败：{e}')
    def apply_preset(self,event=None):
        data=self.presets.get(self.preset_var.get(),{})
        for key,var in [('width',self.width),('height',self.height),('quality',self.quality)]:
            if key in data:var.set(data[key])
        for key,var in [('ratio',self.ratio_var),('crop_mode',self.crop_mode),('format',self.out_format)]:
            if key in data:var.set(data[key])
        for key,var in [('white_bg',self.white),('ai_bg',self.ai_bg)]:
            if key in data:var.set(data[key])
        self.show_preview()
    def save_current_preset(self):
        name=simpledialog.askstring('保存预设','请输入预设名称：',parent=self.root)
        if not name:return
        try:
            c=self._get_cfg(preview=True);ratio_name=self.ratio_var.get()
            data={'width':str(c['width']),'height':str(c['height']),'quality':str(c['quality']),'ratio':ratio_name,'crop_mode':c['crop_mode'],'format':c['format'],'white_bg':c['white_bg'],'ai_bg':c['ai_bg']}
            self.presets[name]=data;save_presets(self.presets);self.preset_box['values']=list(self.presets);self.preset_var.set(name);self._log(f'已保存预设：{name}')
        except Exception as e:messagebox.showwarning('无法保存',str(e))
    def start(self):
        try:cfg=self._get_cfg()
        except Exception as e:messagebox.showwarning('检查设置',str(e));return
        if cfg['ai_bg']:
            try:import rembg
            except ImportError:
                if not messagebox.askyesno('缺少AI抠图组件','当前启用了AI智能去背景，但尚未安装 rembg。是否继续安装普通处理任务？\n\n选择“否”将取消本次任务。'):return
                cfg['ai_bg']=False;self.ai_bg.set(False)
        if not self.output_dir:self.output_dir=str(Path(self.files[0]).parent/'ImageBatch_Output');self.out_label.config(text=self.output_dir)
        Path(self.output_dir).mkdir(parents=True,exist_ok=True);self.running=True;self.pause_event.set();self.cancel_event.clear();self.start_btn.config(state='disabled');self.pause_btn.config(state='normal',text='暂停');self.cancel_btn.config(state='normal');self.progress.configure(maximum=len(self.files),value=0);self.status.config(text='任务启动中……')
        threading.Thread(target=self._worker,args=(self.files[:],cfg,self.output_dir),daemon=True).start()
    def toggle_pause(self):
        if not self.running:return
        if self.pause_event.is_set():self.pause_event.clear();self.pause_btn.config(text='继续');self.status.config(text='任务已暂停')
        else:self.pause_event.set();self.pause_btn.config(text='暂停');self.status.config(text='任务继续处理中')
    def cancel(self):
        if self.running:self.cancel_event.set();self.pause_event.set();self.status.config(text='正在停止任务……')
    def _worker(self,files,cfg,output):
        ok=bad=done=0;total=len(files)
        for i,source in enumerate(files):
            if self.cancel_event.is_set():break
            self.pause_event.wait()
            if self.cancel_event.is_set():break
            try:
                im,ext,save=transform_image(source,cfg);src=Path(source);stem=f"{cfg['prefix']}_{cfg['start']+i:0{cfg['digits']}d}" if cfg['rename'] else src.stem
                dest=Path(output)/(stem+ext);n=1
                while dest.exists():dest=Path(output)/f'{stem}_{n}{ext}';n+=1
                tmp=dest.with_name(dest.stem+'.__tmp__'+dest.suffix)
                try:im.save(tmp,**save);os.replace(tmp,dest)
                finally:
                    if tmp.exists():tmp.unlink(missing_ok=True)
                if cfg.get('layout_enabled'):
                    layout_stem=_safe_name(stem)
                    create_layout_variants(im, output, layout_stem, cfg)
                    self.events.put(('log',f'已生成三种排版：{src.name}'))
                ok+=1;self.events.put(('log',f'成功：{src.name} → {dest.name}'))
            except Exception as e:bad+=1;self.events.put(('log',f'失败：{Path(source).name} | {e}'))
            done+=1;self.events.put(('progress',done,total,ok,bad))
        self.events.put(('finished',ok,bad,total,self.cancel_event.is_set()))
    def _poll(self):
        try:
            while True:
                ev=self.events.get_nowait()
                if ev[0]=='log':self._log(ev[1])
                elif ev[0]=='progress':
                    _,d,t,ok,bad=ev;self.progress['value']=d;self.status.config(text=f'处理中：{d}/{t} · 成功 {ok} · 失败 {bad}')
                elif ev[0]=='finished':
                    _,ok,bad,total,cancelled=ev;self.running=False;self.start_btn.config(state='normal');self.pause_btn.config(state='disabled',text='暂停');self.cancel_btn.config(state='disabled');msg=f'已取消：成功 {ok}，失败 {bad}，未处理 {total-ok-bad}' if cancelled else f'处理完成：成功 {ok}，失败 {bad}，共 {total} 张';self.status.config(text=msg);self._log(msg+f'。输出目录：{self.output_dir}');messagebox.showinfo('任务结束',msg+'\n\n输出位置：\n'+self.output_dir)
        except queue.Empty:pass
        self.root.after(100,self._poll)

def main():
    if Image is None:
        root=tk.Tk();root.withdraw();messagebox.showerror('缺少依赖','请先运行“安装依赖.bat”。');return
    root=tk.Tk();ImageBatchPro(root);root.mainloop()
if __name__=='__main__':main()
