# PaperBoom 快速使用指南

## 已配置完成 ✅

- **Conda 环境**: `paperboom` (Python 3.10)
- **Zotero User ID**: your_user_id_here
- **Zotero API Key**: 已配置

## 使用方式

### 方式 1: Windows 批处理脚本 (最简单)
```bash
d:/AIWorkplace/paperboom/paperboom.bat search "关键词" --limit 50
```

### 方式 2: 直接命令
```bash
D:/CONDAA/envs/paperboom/python.exe d:/AIWorkplace/paperboom/main.py search "关键词"
```

## 常用命令

### 基本搜索
```bash
# 搜索并导入到 Zotero
paperboom.bat search "vision transformer" --limit 20

# 搜索并指定 Collection
paperboom.bat search "diffusion model" --collection "Generative AI"

# 只搜索不导入 (预览结果)
paperboom.bat search "deep learning" --no-import

# 仅最近 N 天的论文
paperboom.bat search "reinforcement learning" --recent-days 30
```

### 过滤选项
```bash
# 设置最低相关度阈值 (0.0-1.0)
paperboom.bat search "NLP" --min-relevance 0.5

# 排除某些关键词
paperboom.bat search "transformer" --exclude "survey" "review"

# 限制数量
paperboom.bat search "GAN" --limit 10
```

### 查看 Zotero Collections
```bash
paperboom.bat collections
```

## 自动功能

PaperBoom 会自动:
1. ✅ 按相关度过滤论文
2. ✅ 自动分类到 Zotero Collection
3. ✅ 自动生成标签 (领域、年份、团队规模等)
4. ✅ 检测并跳过重复论文
5. ✅ 生成 Markdown 报告

## 配置文件

- `config/categories.yaml` - 自定义分类规则
- `config/tags.yaml` - 自定义标签规则
- `config/settings.yaml` - 全局设置
- `.env` - Zotero 凭证

## 示例工作流

```bash
# 1. 搜索并导入 Vision Transformer 相关论文
paperboom.bat search "vision transformer" --limit 30 --collection "ViT Papers"

# 2. 搜索并导入 Diffusion Model 论文
paperboom.bat search "diffusion model generative" --min-relevance 0.4 --collection "Generative AI"

# 3. 查看生成的报告
# 报告保存在 reports/ 目录下
```

## 预定义分类

PaperBoom 已预配置以下分类:
- Computer Vision (cv.CV)
- Natural Language Processing (cs.CL)
- Machine Learning (cs.LG, stat.ML)
- Reinforcement Learning
- Robotics (cs.RO)
- Speech & Audio (eess.AS)
- Multimodal
- General AI (cs.AI)

## 故障排除

### 网络错误
如果遇到 arXiv 或 Zotero API 连接问题:
- 检查网络连接
- 工具会自动重试 (最多 3 次)
- arXiv API 有速率限制，工具会自动等待

### Zotero 导入失败
- 确认 API Key 有效
- 确认有足够的 Zotero 存储空间
- 检查 Collection 名称是否合法

### 相关度太低
调整 `--min-relevance` 参数:
```bash
paperboom.bat search "关键词" --min-relevance 0.3  # 更宽松
paperboom.bat search "关键词" --min-relevance 0.7  # 更严格
```
