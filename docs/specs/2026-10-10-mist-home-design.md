# 雾青纸面首页

用户确认首页图片原型后实施。主讲、到期复习、其他在学与专项仍按现有今日待办接口组织；日期、课程名、Day、进度和计数均来自接口，不采用原型示例数字或未提供的讲义标题。

## 视觉与布局

- 青绿主色 `#2B7472`，深墨文字 `#293F3B`，米白纸面 `#F5F4EC`，雾青轻底 `#E5EFEB`。反馈色独立，系统字体栈不变。
- 首页短卷首，标题下方为说明与服务端日期；内容宽度上限1280px。主讲与复习桌面分栏，其他在学是细线列表，专项为低矮横条。
- 主讲采用书签与插画纸框，唯一主行动清晰可见。正常可学状态不重复显示徽标，生成中、失败、待审等状态仍保留。
- 640px以下收起装饰封面；1024px以下导航收进菜单。两类课程看板保留原有独立滚动与可调整侧栏。
- 新浏览器默认雾青山水；已有背景选择继续生效，旧预设与自选图片保留。用户可在「背景」里切换雾青山水。

## 素材与生成提示词

使用内置 image_gen 生成原创无字插画，随后用现有 sharp 压缩为WebP；未新增依赖。页面标签、胶带、纸框与Day编号由HTML/CSS绘制，图片不含产品文案。

### 课程封面

保存于 `frontend/public/study-cover-countryside.webp`，600×800，约160KiB。提示词：

> Use case: illustration-story. Asset type: decorative portrait book-cover artwork for a Chinese learning dashboard, to be placed inside a small paper frame with DAY number added separately in HTML. Generate a portrait image approximately 3:4. A serene hand-painted countryside in watercolor and colored pencil: winding pale path from foreground meadow towards small white houses nestled among green hills, layered distant blue-green mountains, bright soft blue sky and white clouds. Gentle lush sage and emerald foliage, a few pale wildflowers, warm sunlight. Refined illustrated travel journal feeling, visible subtle pencil strokes and watercolor paper, inviting and calm. Composition readable at small thumbnail size; upper right mostly open sky for a separate UI bookmark. Palette vibrant but restrained, teal green and sky blue with creamy highlights. Full bleed art only, NO typography, letters, numbers, captions, frame, tape, logo, watermark, characters or interface. This is an original illustration inspired by the countryside mood of our approved prototype.

### 卷首背景

保存于 `frontend/public/app-bg-mist.webp`，1800×603，约69KiB。提示词：

> Use case: illustration-story. Asset type: wide decorative header background for Chinese daily learning website. Generate a panoramic landscape approximately 3:1. Traditional Chinese countryside interpreted as light contemporary watercolor on warm ivory paper: misty layers of low sage and blue-green mountains across distant horizon, a quiet lake, tiny white-walled village towards right third, airy drooping willow leaves ONLY at extreme upper right edge. Pale muted sage green, cream and cool gray-blue, peaceful morning daylight. Left third and upper area mostly empty light cream mist for dark interface title rendered separately. Detail concentrated in center-right. Delicate realistic watercolor marks, no black heavy peaks, no dramatic cliffs, no contrasty ink rocks, no frame. At bottom illustration gradually fades into plain warm ivory paper. Restrained exquisite editorial illustration. Full bleed art only: NO words, letters, labels, captions, numbers, logos, characters, interface or watermark.

## 验证边界

浏览器验收沿用隔离API夹具和虚拟会话，检查五页面×五宽度、背景选择刷新记忆、插画加载、空/待审状态与既有看板交互。截图中的数据仅为验收数据，不涉及真实账号、数据库写入或付费模型调用。
