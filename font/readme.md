# HiAgentSystem 前端

基于 Vue 3 + Vite + Element Plus 构建的 Agent 交互界面。

## 环境要求

- Node.js >= 18
- npm >= 9

## 安装依赖

```bash
npm install
```

> 所有依赖均已在 `package.json` 中声明，执行 `npm install` 后自动安装，无需单独安装。

## 主要依赖包

### 核心框架

| 包名 | 版本 | 说明 |
|------|------|------|
| `vue` | ^3.4.27 | 前端框架 |
| `vue-router` | ^4.1.6 | 路由管理 |
| `element-plus` | ^2.2.20 | UI 组件库 |
| `@element-plus/icons-vue` | ^2.0.10 | Element Plus 图标库 |

### 功能依赖

| 包名 | 版本 | 说明 |
|------|------|------|
| `marked` | ^17.0.5 | Markdown 渲染（Agent 输出展示） |
| `dompurify` | ^3.3.0 | HTML 净化，防止 XSS |
| `axios` | ^1.2.0 | HTTP 请求 |

### 样式相关

| 包名 | 版本 | 说明 |
|------|------|------|
| `less` | ^4.1.3 | Less 预处理器 |
| `sass` | ^1.56.1 | Sass 预处理器 |
| `lib-flexible` | ^0.3.2 | 移动端自适应布局 |

### 开发工具

| 包名 | 版本 | 说明 |
|------|------|------|
| `vite` | ^5.2.12 | 构建工具 |
| `@vitejs/plugin-vue` | ^5.0.5 | Vite Vue 插件 |

## 启动开发服务器

```bash
npm run dev
```

默认运行在 http://localhost:5173

## 构建生产包

```bash
npm run build
```
