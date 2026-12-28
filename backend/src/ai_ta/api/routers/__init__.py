from ai_ta.api.routers import agent, bench, chat, kb, learning, records, system

# agent、learning 是新版網站使用的路由；chat、bench、records 給 /dev 的舊版頁面與基準測試使用
ALL = [system.router, agent.router, learning.router, chat.router, kb.router, bench.router, records.router]
