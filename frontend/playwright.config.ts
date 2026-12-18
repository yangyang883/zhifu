import { defineConfig } from '@playwright/test'
const chromiumPath = process.env.PLAYWRIGHT_CHROMIUM_PATH
export default defineConfig({testDir:'./e2e',use:{
  ...(chromiumPath ? {launchOptions:{executablePath:chromiumPath}} : {channel:'msedge'}),
  baseURL:'http://127.0.0.1:5185',viewport:{width:1440,height:1000}
},webServer:{command:'npm run dev -- --port 5185 --strictPort',url:'http://127.0.0.1:5185',reuseExistingServer:true},reporter:'list'})

