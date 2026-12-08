import { defineConfig } from '@playwright/test'
export default defineConfig({testDir:'./e2e',use:{channel:'msedge',baseURL:'http://127.0.0.1:5185',viewport:{width:1440,height:1000}},webServer:{command:'npm run dev -- --port 5185 --strictPort',url:'http://127.0.0.1:5185',reuseExistingServer:true},reporter:'list'})

