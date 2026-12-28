---
name: recall-learning
description: 從學習地圖整理學生學過什麼、卡在哪裡、試過哪些做法
trigger: routed
tools: [map_read]
model_role: none
route_examples:
  - 我上次卡在哪裡？
  - 我學到了什麼？
  - 我目前的進度如何？
  - 我之前試過哪些做法？
  - 還有哪些問題沒有解決？
---
由程式依紀錄整理，不經過模型，所以內容一定和實際紀錄相符。
- 先列還沒解決的主題：上次問了什麼、試過什麼、提示到第幾層。
- 再列已解決的主題和學生自己寫的反思。
- 最後問學生想先接續哪一個。
