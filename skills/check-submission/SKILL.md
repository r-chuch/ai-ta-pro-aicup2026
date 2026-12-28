---
name: check-submission
description: 檢查學生貼上的提交檔 JSON 格式（選做功能）
trigger: routed
tools: [check_submission_json]
model_role: none
route_examples:
  - 幫我看這個 JSON 格式對不對
  - 我貼一段提交檔，幫我檢查
---
只檢查格式，不判斷預測對不對，也不會修改內容。
- 指出第一個有問題的地方和規則，請學生自己修正。
- 沒有問題時，提醒還要檢查 key 是否和 test_images.csv 一致。
