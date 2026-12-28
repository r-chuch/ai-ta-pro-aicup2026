---
name: analyze-student
description: 判斷學生這一輪的意圖、有沒有換題、是否還卡著、有沒有提出想法或嘗試
trigger: always
tools: [thread_history]
model_role: analyzer
---
判斷學生的訊息裡，有沒有說出自己的想法或做過的嘗試。
- idea：學生提出自己的猜測、理由、選擇或計畫。
- attempt：學生說自己已經做了什麼，或做完的結果。
- none：只有提問、抱怨、催促，沒有自己的想法。
kind 填其中一種。quote 從訊息裡原封不動抄出那一句；none 時填空字串。
