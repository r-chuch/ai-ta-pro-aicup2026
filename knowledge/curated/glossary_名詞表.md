---
id: glossary
title: 名詞表
doc_type: [faq, task, data]
phases: [task, data, modeling, submission]
updated: 2026-12-14
---

# 名詞表

> AI TA 自編名詞表。定義以官方文件為準，每節註明出處；學生看不懂文件用語時先查這裡。

## EO 與 IR

EO（electro-optical）是可見光影像，IR（infrared）是紅外熱影像。依〈資料集說明〉：EO 與 IR 使用相同檔名，同名者是同一時刻拍攝的配對影像；兩種模態的解析度與視角不同，標註各自使用該影像的座標系統，**不保證像素對齊**。競賽規則頁所稱的 RGB 就是本資料集的 EO。

## 三種類別：solar_panel、hotspot、crack

依〈資料集說明〉的「類別」：`solar_panel` 是太陽能板模組；`hotspot` 是熱斑異常，**只出現在 IR**；`crack` 是裂紋異常，**只出現在 EO**。提交檔的 label 也只能是這三種。

可以反問學生：如果你的模型在 EO 影像上預測出 hotspot，該怎麼處理？

## Group（train_groups.csv）

依〈資料集說明〉的「分組資訊」：`train_groups.csv` 有 `frame_id` 與 `group` 兩欄；group 相同的影格來自同一次連續拍攝，畫面高度相似。test 不提供分組資訊。切驗證集時要以 group 為單位，否則同一段影片的相鄰影格會同時出現在訓練與驗證集，驗證分數會偏高。做法見講義〈驗證集切分〉。

## Polygon 與 points

訓練標註是 labelme 格式的多邊形（polygon），每個物件由一串頂點座標描述。依官方評分說明，提交檔中每個物件的 `points` 是 2 到 100 個頂點的座標，採該影像自己的像素座標。轉成偵測模型的框或從框轉回多邊形的方法見講義〈偵測模型與多邊形輸出〉。

## TIoU 與 F1(TIoU)

TIoU 是官方用來衡量預測多邊形與標準答案重疊程度的分數，F1(TIoU) 則在配對後同時考量漏檢、重複偵測與多餘偵測。精確公式、門檻與各類別的整合方式見官方評分說明第 5、6 節；直覺解釋見講義〈評分指標與優化方向〉。

## reason 與 F1(TEXT)

`reason` 是 hotspot、crack 物件的根因說明文字，以中文撰寫；solar_panel 不需要，填了也不會被讀取。F1(TEXT) 以 BERTScore 的 F1 衡量預測 reason 與參考描述的語意相似度，**只計算完成實例配對的異常區域**（同一張影像、同一類別、IoU ≥ 0.5、一對一）。依官方評分說明，reason 最多 500 字元，缺漏不會退件但配對成功時記 0 分；BERTScore 的模型與換算設定見第 7 節。

## Public 與 Private Leaderboard

依〈競賽規則〉：提交期間只顯示 Public 分數與 Public Leaderboard，以最後一次有效提交排名（〈官方評分說明〉Q21 則說保留最高分，兩份文件不一致，以主辦單位公告為準）；截止後以最後一次有效提交計算 Private 分數，**最終排名看 Private**。兩者使用同一份提交，沒有額外的 Private 上傳機會。

## 有效提交與退件

依官方評分說明第 3、9 節：提交檔必須是 UTF-8（不含 BOM）的標準 JSON，key 要與 `test_images.csv` 完全一致（例如 `test/EO/image/test_001.jpg`），檔案在 50 MB 以內，數值不可以是 NaN。任何一項不符，整份提交都會被退件；退件不產生分數（不是以 0 分計算）。上傳前先用 `make_submission.py --check` 檢查。

可以反問學生：你存檔時有沒有用 `allow_nan=False`？編碼是 `utf-8` 還是 `utf-8-sig`？

## 中英文用語對照

看英文教學或錯誤訊息時，可以用這張表對照講義裡的說法。

| 中文 | 英文 | 講義 |
|---|---|---|
| 類別不平衡、過採樣、類別權重 | class imbalance, oversampling, class weights | 類別不平衡 |
| 資料洩漏、交叉驗證、折外預測 | data leakage, cross validation, out-of-fold (OOF) prediction | 驗證集切分 |
| 資料增強、顏色抖動、馬賽克增強 | data augmentation, color jitter, mosaic | 資料增強 |
| 熱影像、偽彩色、灰階 | thermal image, pseudo-color / colormap, grayscale | 熱影像處理 |
| 信心門檻、非極大值抑制、框融合 | confidence threshold, non-maximum suppression (NMS), box fusion | 門檻與後處理 |
| 軸對齊框、旋轉框、多邊形、角點 | axis-aligned box, oriented bounding box (OBB), polygon, corners | 偵測模型與多邊形輸出 |
| 過擬合、欠擬合、提早停止 | overfitting, underfitting, early stopping | 訓練與除錯 |
| 顯示記憶體不足、批次大小、梯度累積 | CUDA out of memory (OOM), batch size, gradient accumulation | 訓練與除錯 |
| 漏檢、誤報、精確率、召回率 | false negative, false positive, precision, recall | 錯誤分析 |
| 微調、檢索、生成 | fine-tuning, retrieval, generation | 根因文字生成 |
