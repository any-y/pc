# ImageBatch Pro V4.0

Windows 中文电商图片批处理工具。

## V4.0 新增
- 智能商品图模板排版：每张图片额外生成 1:1（1200×1200）、3:4（1200×1600）、16:9（1600×900）三种 JPG 版式。
- 可自定义主标题、副标题和外层背景色。
- 排版结果分别保存到输出目录下的“智能排版输出”三个子目录。
- 这是本地模板合成，不是生成式 AI 场景生成；原图主体不会被AI重绘。

## 保留功能
- 批量尺寸调整、比例留白/裁切、背景色合成
- JPG/PNG/WEBP 输出及质量控制
- 批量重命名、平台预设、预览、任务暂停/继续/取消
- 可选 rembg AI 抠图组件

## 安装
1. 安装 Python 3.10+ 并勾选 Add Python to PATH。
2. 双击“安装依赖.bat”。
3. 双击“启动软件.bat”。
4. 如需 AI 抠图，另行运行“安装AI抠图组件.bat”。

## 打包 EXE
安装依赖后执行：
`python -m pip install pyinstaller`
`pyinstaller --noconfirm --onefile --windowed --name ImageBatchPro imagebatch_pro.py`

## 注意
- 默认输出到独立目录，不覆盖原图。
- 建议先用少量图片测试版式与字体。
- Windows 中文字体会优先使用微软雅黑/黑体；其他系统可能回退到默认字体。


## 无 Python 的 EXE 构建
请查看 `一键构建说明.md`。本项目提供 GitHub Actions Windows 云端构建配置，可在不安装本地 Python 的情况下生成 Windows x64 EXE。
