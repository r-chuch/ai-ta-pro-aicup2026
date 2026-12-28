---
name: record-learning
description: 每輪結束後自動把疑惑、想法、嘗試與提示貼到學習地圖
trigger: always
tools: [map_write]
model_role: none
---
由程式執行，不經過模型。
- 疑惑、想法、嘗試一律保存學生的原話。
- 提示只存一句話，並標示是第幾層。
- 同一題的便利貼依先後連線；和其他主題的內容相近時，另外連一條虛線。
