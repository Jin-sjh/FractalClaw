# 前端子项目规则（cyberpunk-portfolio）

适用于 `cyberpunk-portfolio/` 下的全部文件。这是一个独立的 Vue 3 + Vite + TypeScript + Tailwind CSS 4 子项目，与 Python 包无依赖关系。通用做法见 `vr-frontend-ui-engineering`，本文只写这里特有的约定。

## 约定

- 技术栈以 `package.json` 为准：Vue ^3.5、Vite ^6、TypeScript ~5.6、`vue-tsc` 类型检查、Tailwind CSS ^4（经 `@tailwindcss/vite` 接入）。不引入第二套 UI 框架。
- 脚本：`dev`（vite）、`build`（`vue-tsc -b && vite build`）、`preview`。类型错误会让 `build` 失败，不得用跳过类型检查的方式绕过。
- 组件放在 `src/components/`，以 `*Section.vue`（页面区块）和 `ProjectCard.vue` 的命名方式新增。
- 当前仓库没有提交 `package-lock.json`。新增依赖时由人决定是否提交锁文件（见执行记录的待决事项）。

## 验证

- 改动后运行：`npm install`（首次或依赖变化后）再 `npm run build`。
- 界面改动还要用浏览器实际打开检查；目标 Agent 没有浏览器工具时在验证记录里注明“未做真实浏览器验证”。
