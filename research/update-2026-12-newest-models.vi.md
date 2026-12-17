# Cập nhật Nghiên cứu Dịch thuật bằng LLM — Tháng 12/2026
## Các thế hệ mới nhất: Qwen 3.8 → Qwen 4 và Gemma 4 (trọng số mở) so với Gemini 3.8 / Gemini 4 (trọng số đóng)

**Tài liệu này là gì.** Bản cập nhật cho báo cáo tháng 12/2026 *"LLM-Based Translation Tools"* (cùng thư mục). Bản cập nhật làm mới phần lỗi thời nhanh nhất — các thế hệ mô hình — và bổ sung phần tập trung vào tiếng Việt. Nội dung bao gồm các dòng mô hình trọng số mở mới nhất (Qwen 3.8, Qwen 4, Gemma 4) và trọng số đóng (Gemini 3.8 Flash, Gemini 4 Argon/Carbon/Neon/Hydrogen): chất lượng dịch, chi phí, tốc độ, và những thay đổi cho người chọn hệ thống dịch. Mọi khẳng định đều có trích dẫn tới §8.
**Ngày dữ liệu:** 15/12/2026.

---

## 0. Tóm tắt

1. **Mô hình trọng số mở nay thực sự cạnh tranh được về dịch thuật.** Trong một bài đo 40 hệ thống (27 mô hình chạy cục bộ, 13 hệ thống đám mây), Gemma 4 31B IT là mô hình cục bộ điểm cao nhất và **vượt cả DeepL**; trên FLORES+, Gemma 4 26B-A4B đạt COMET-22 ≈ 89,2 và Qwen4-35B-A3B ≈ 88,8 — chỉ cách các mô hình dẫn đầu đám mây ~1–2 điểm, với chi phí trên mỗi ký tự bằng không.[13][14]
2. **Qwen4-35B-A3B (3/12/2026; giấy phép Apache 2.0; 35B tổng / 3B hoạt động; ngữ cảnh gốc 1 triệu token) vượt Qwen3.8-27B ở 10/12 bài đo — nhưng có điểm yếu đa ngôn ngữ:** khoảng 1 trong 7 câu trả lời bằng tiếng châu Âu chứa ký tự tiếng Trung lạc hoặc từ sai hệ chữ trong một thử nghiệm độc lập; một LoRA cộng đồng (sửa lớp cuối) được cho là loại bỏ phần lớn lỗi này.[7][8][9][11][12]
3. **Gemini 4 là dòng dịch tốt nhất từ trước tới nay của Google — nhưng vẫn chưa phải số một toàn cục.** Điểm MQM trung bình (22 ngôn ngữ): Gemini 4 Carbon 95,89; Neon 95,60; Argon 95,43; Hydrogen 93,87 — so với GPT-6.2 Astra 98,42 và Claude Fable 5.2 97,62. Lợi thế của Gemini 4 là hiệu suất trên giá và ngữ cảnh: Carbon tốn ≈ $2,66 cho 100 bản dịch, so với $11,85 của Astra.[1]
4. **"Mới nhất" ≠ "tốt nhất" — hãy kiểm tra đúng phiên bản trên ngôn ngữ của bạn.** Gemini 4 Hydrogen điểm *thấp hơn* Gemini 4 Argon ra mắt trước đó; GPT-6.2 Sol thua GPT-6.1 Sol ở 7/25 ngôn ngữ; Qwen4 có lỗi lẫn hệ chữ. Nâng cấp phiên bản thường giúp ích, nhưng không phải luôn luôn.[1][8]
5. **Chất lượng tiếng Việt ở mức trung bình khá và còn dư địa cải thiện.** Trên 22 mô hình, MQM trung vị của tiếng Việt là 96,06 (cao hơn Thái/Nhật; thấp hơn Đức/Tây Ban Nha). Cao nhất: GPT-6.2 Astra 98,50; đáng tiền nhất: GPT-6.2 Sol 98,38 với chi phí chỉ bằng ~1/4. Với yêu cầu tuân thủ đầy đủ (giọng điệu, thẻ HTML, định dạng, trung lập giới) cho Anh→Việt, Intento chỉ tìm được hai giải pháp một bước đạt chuẩn — Claude Opus 4.8 ($16,82/triệu ký tự) và Fable 5.[1][21]
6. **Văn phong/đại từ nhân xưng là vấn đề khó nhất của tiếng Việt với LLM** — các bài đo độ tự nhiên cho thấy mô hình hay dùng sai đại từ và sai sắc thái lịch sự; giám khảo AI và người chấm không đồng thuận về mô hình nào "nói tiếng Việt" nhất.[22]

---

## 1. Trọng số mở: dòng Qwen 3.8 → Qwen 4

**Qwen3.8-27B** (Hugging Face, 5/8/2026). Dense 27B, Apache 2.0, ngữ cảnh 262K token mở rộng tới 1M, nhận văn bản+ảnh+video. Là mô hình mở chủ lực của thế hệ 3.8.[7]

**Qwen3.8-Flash-Next** (24/8/2026). MoE, 125B tổng / 6B hoạt động (+51B embedding n-gram), theo Giấy phép Cộng đồng Qwen. Đây là bản xem trước kiến trúc Qwen4: Gated DeltaNet + Qwen Sparse Attention, Gated Residual, bảng embedding n-gram, optimizer Muon. Điểm đa ngôn ngữ: MGSM 89,33; MMMLU 84,86; INCLUDE 78,40.[7][27]

**Qwen4-35B-A3B** (3/12/2026) — Qwen 4 mở đầu tiên. Apache 2.0. MoE: 35B tổng, 3B hoạt động mỗi token, cộng 20B embedding n-gram và 2B MTP; 40 lớp, 256 expert; **ngữ cảnh gốc 1.048.576 token**; văn bản, ảnh, video; trọng số đầy đủ 113,6 GB / FP8 60,2 GB. Vượt Qwen3.8-27B ở 10/12 bài đo (chênh lệch lớn nhất ở tác vụ agent/lập trình), hòa 6–6 với Flash-Next to hơn nhiều, và trả lời nhanh gấp đôi với chi phí thấp hơn 75% mỗi tác vụ trong một thử nghiệm.[7][8][9]

**Qwen4-Max** (16/11/2026) — đầu tàu API đóng: 2,4T tổng / ~71B hoạt động, ngữ cảnh 1M, $1,50/triệu token vào + $4,50/triệu token ra (rẻ hơn Qwen3.8-Max 25%); các chỉ số độc lập xếp nó trên phiên bản cũ (Vals 63,20 so với 59,05; Artificial Analysis Intelligence 43 so với 34, với chi phí mỗi tác vụ chỉ bằng một phần ba).[10]

**Bằng chứng dịch thuật của Qwen4-35B-A3B:**
- **FLORES+ (1.012 câu × 76 hướng):** COMET-22 88,76 tổng thể (88,81 Anh→X, 88,70 X→Anh), chrF++ ≈ 58–60. Kém Gemma 4 26B-A4B chút ít về tổng thể (89,19) nhưng *vượt rõ rệt* ở Anh→các tiếng Baltic (89,12 so với 85,60). Lượng tử hóa W4A16 chỉ mất 0,4–0,6 COMET.[13]
- **Lỗi đa ngôn ngữ:** thử nghiệm độc lập trên 20 ngôn ngữ / 10 hệ chữ (gồm cả tiếng Việt) ghi nhận lỗi lẫn ký tự và sụt chất lượng; một adapter nhỏ (~16–97 MB, chỉ sửa lớp cuối) nâng chrF++ Euro-MT từ 60,76 lên ≈62,5 và vượt Qwen3.8-27B-FP8, Hy-MT3-7B và Tower-Plus-9B ở dịch tiếng châu Âu trong nghiên cứu đó. Một thử nghiệm khác cho thấy ~1/7 câu trả lời tiếng châu Âu có ký tự lạc hệ chữ trước khi sửa.[8][11][12]
- **Kết luận:** Qwen4-35B-A3B là mô hình tổng quát mạnh cho dịch thiên về tiếng Anh và ngữ cảnh dài, và dịch tiếng châu Âu khá *nếu có* adapter đa ngôn ngữ; nếu không có "rào chắn", nó chưa thể thay thế trực tiếp mô hình dịch chuyên dụng ở các hệ chữ ngoài Trung/Anh.[8][11]

## 2. Trọng số mở: Gemma 4

**Ra mắt.** 2/4/2026 — dòng mở mạnh nhất của Google, và là Gemma đầu tiên theo **giấy phép Apache 2.0** hoàn toàn thông thoáng. Năm kích thước: E2B, E4B, 12B, 26B-A4B (MoE), 31B (dense). Ngữ cảnh: 128K (E2B/E4B) tới 256K (12B/26B/31B). Đa phương thức: văn bản, ảnh, video; đầu vào âm thanh trên E2B/E4B/12B. Huấn luyện trên 140+ ngôn ngữ, hỗ trợ sẵn 35+. Xây từ cùng nghiên cứu với Gemini 3; 31B xếp #3 mô hình mở trên bảng Arena và 26B xếp #6. Có chế độ suy luận (thinking), gọi hàm, xuất JSON.[4][5][6]

**Hiệu năng dịch thuật (bằng chứng mở mạnh nhất tới nay):**
- **Bài đo 40 hệ thống (12/2026):** Gemma 4 31B IT là mô hình cục bộ tốt nhất tổng thể và vượt DeepL; lựa chọn cục bộ tốt nhất cho Tây Ban Nha, Bồ Đào Nha (Brazil) và Trung→Anh. Chi phí: ~20 GiB RAM, ~5,5 giây/câu trên MacBook Pro M6 — hơi chậm cho dùng hằng ngày, nên tác giả gợi ý thêm: mô hình MoE (Index-Translate 35B-A3B / Hy-MT2 30B-A3B) cho tốc độ, PLaMo 3 Translate 8B hoặc Hy-MT2 7B dưới 8 GiB, PLaMo 2B / Index-Translate 2B dưới 4 GiB.[14]
- **FLORES+:** Gemma 4 26B-A4B (BF16) đạt COMET-22 89,19 tổng thể (89,57 Anh→X; 88,80 X→Anh), chrF++ 60,3 — con số trọng số mở tốt nhất trong khung đo đó. Lượng tử hóa rất "nhẹ tay": bản trộn INT4/INT8 chỉ mất 0,06 COMET, còn bản AWQ INT4 thuần mất 0,41 (đáng kể ở 26/38 ngôn ngữ).[13]
- **Trung ↔ Đông Nam Á:** trong thử nghiệm của Đại học Khoa học Kỹ thuật Côn Minh, Gemma 4 12B thắng Qwen3.5-9B ở cả 14/14 hướng Trung↔Đông Nam Á trên cả BLEU và COMET (ví dụ Miến→Trung 30,88 so với 13,16); khoảng cách Việt→Trung dưới 1 điểm BLEU (41,56 so với 40,74). Gemma 4 trở thành mô hình nền của Xiaoyu-MT.[20]
- **WMT26:** Gemma 4 31B IT là *giám khảo chất lượng cạnh tranh được* (nhóm dẫn đầu ở tác vụ QE; các hệ Gemma 4 trọng số mở "cạnh tranh được với những giám khảo độc quyền mạnh nhất"); Gemma 4 4B xuất hiện như một hệ dịch ở hướng Anh→Trung phồn thể; hệ phụ đề ReopenAI (Hy-MT2-7B + Gemma-4-12B-it) dẫn đầu cả năm hướng phụ đề nguồn tiếng Trung.[20][24][25]
- **Intento (Anh→Việt):** Gemma 4 của Google vào danh sách "Top 8 theo MetricX" (MetricX 1,16; xếp thứ 7/42 theo chỉ số tự động) — mô hình mở xếp cao nhất cho Anh→Việt.[21]

**Kết luận:** Gemma 4 là mô hình mở toàn diện nhất cho dịch thuật tính đến 12/2026, đặc biệt cho chạy trên thiết bị; để dùng thực tế: 31B (chất lượng) hoặc 26B-A4B / 12B (cân bằng).

## 3. Trọng số đóng: Gemini 3.8 Flash và dòng Gemini 4

**Đội hình Gemini 4** (tất cả đều ngữ cảnh 1M token, nhận văn bản/ảnh/âm thanh/video/PDF, có các mức suy luận; không mở trọng số):[15][16][17][18]

| Mô hình | Ra mắt | Định vị | Giá /1M token (vào/ra) | MQM dịch (22 ngôn ngữ)[1] | Chi phí ghi nhận /100 bản dịch[1] |
|---|---|---|---|---|---|
| Gemini 4 Argon | 13/10/2026 | Suy luận tiết kiệm | $2→$4 / $10→$20 (từ 1/12) | 95,43 (hạng 12) | $2,68 |
| Gemini 4 Carbon | 10/11/2026 | Suy luận mạnh nhất | $2→$4 / $10→$20 (từ 1/12) | **95,89** (hạng 9) | $2,66 |
| Gemini 4 Hydrogen | 12/11/2026 | Nhanh, thường nhật; duy nhất có bậc miễn phí | $1,50 / $7,50 | 93,87 (hạng 16) | $2,90 |
| Gemini 4 Neon | 18/11/2026 | Cân bằng, tiệm cận frontier | $3 / $15 | 95,60 (hạng 10) | $7,42 |

Giá Batch/Flex bằng một nửa; cache chỉ ở dạng ngầm định. Google xếp tầng: Carbon ≈ Claude Fable 5.2 / GPT-6.2 Astra; Neon ≈ Opus 5.5 / GPT-6.2 Sol; Hydrogen ≈ Sonnet 5.5 / GPT-6.1 Terra. Đáng chú ý: Google **không có mô hình Gemini 4 nào ở phân khúc giá rẻ** (Hydrogen đắt gấp ~15 lần giá niêm yết của các mô hình hạng Haiku/Luna), và Hydrogen là mô hình duy nhất có bậc miễn phí.[15][17][18]

**Bằng chứng dịch thuật:**
- **Gemini 4 Argon vượt Gemini 3.8 Flash và cả bản dịch người trên sách thật.** Một nghiên cứu 365 trang qua 14 ngôn ngữ nguồn (Latinh, Hy Lạp, Hebrew/Aramaic/Ả Rập/Ba Tư, Phạn/Pali/Trung, các tiếng châu Âu), chấm mù, cho thấy Gemini 4 Argon qua CLI đạt 4,57/5 điểm trung thành, so với 4,34 của Gemini 3.8 Flash CLI và 4,05 của bản dịch người đã xuất bản — và đảo nghĩa câu chỉ ở 11 trang, so với 32 (3.8 Flash) và 46 (bản người). Không có nhóm nào nó kém hơn.[19]
- **WMT26:** Gemini 3.1 Pro (thế hệ trước) là hệ điểm cao nhất ở Anh→Hàn (83,5), Anh→Thái (86,2) và đồng hạng nhất Anh→Indonesia (83,5); các giám khảo dựa trên Gemini mạnh nhất ở phát hiện lỗi theo đoạn trong tác vụ QE. Cảnh báo: trong một nghiên cứu bản địa hóa tiếng Hàn, Gemini 3.1 Pro nhét cả phần suy luận vào bản dịch, khiến chúng dài gấp ~16 lần bản tham chiếu — cần đề phòng "rò rỉ suy luận" khi chạy thực tế.[20][24]
- **Gemini 3.8 Flash** là lựa chọn tiết kiệm của Google (MQM 92,82; hạng 17/22; $1,75/100 bản dịch — rẻ nhất trong dòng Google được ghi nhận) và được dùng rộng rãi làm mốc so sánh trong các nghiên cứu 2026.[1][19]

**Kết luận:** Gemini 4 Carbon là mô hình dịch tốt nhất của Google cho công việc cần chất lượng với chi phí gần mức tiết kiệm; Neon khi cần chất lượng suy luận; Hydrogen cho khối lượng lớn rẻ/nhanh; Argon vẫn là lựa chọn suy luận tiết kiệm, ổn định. Không mô hình nào đứng đầu bảng tổng thể — hiện tại vị trí đó thuộc về OpenAI/Anthropic (GPT-6.2 Astra 98,42; Fable 5.2 97,62; GPT-6.2 Sol 97,95 với giá bằng 1/4).[1]

## 4. Bảng so sánh trực tiếp (dữ liệu dịch thuật 11–12/2026)

| Mô hình | Trọng số | MQM trung bình (22 ngôn ngữ)[1] | $ /100 bản dịch[1] | Điểm đáng chú ý về dịch |
|---|---|---|---|---|
| GPT-6.2 Astra | đóng | **98,42** | $11,85 | Dẫn đầu ở 18/25 ngôn ngữ; tốt nhất tổng thể.[1] |
| GPT-6.1 Sol Pro | đóng | 98,17 | $10,21 | Nhất ở Tây Ban Nha, Nhật, Thụy Điển, Hindi.[1] |
| GPT-6.2 Sol | đóng | 97,95 | **$2,96** | Đáng tiền nhất trong top 5; trung vị nhanh nhất top 7 (13,3 giây).[1] |
| Fable 5.2 (Anthropic) | đóng | 97,62 | $20,23 | Claude tốt nhất; ngữ cảnh 1M; +2,03 so với 5.1; "sàn" điểm tài liệu tốt nhất.[1][2] |
| Gemini 4 Carbon | đóng | 95,89 | $2,66 | Tốt nhất của Google; kém Astra 2,53 điểm.[1] |
| Gemini 4 Neon | đóng | 95,60 | $7,42 | 51,7% token đầu ra là suy luận; đắt trên mỗi tài liệu.[1] |
| Gemini 4 Hydrogen | đóng | 93,87 | $2,90 | Thấp hơn Argon đời trước; có bậc miễn phí; suy luận 30,6%.[1] |
| Gemini 3.8 Flash | đóng | 92,82 | $1,75 | Mốc nền tiết kiệm của Google.[1][19] |
| Qwen4-35B-A3B | **mở (Apache 2.0)** | không có dòng MQM | $0 (tự vận hành) | FLORES+ COMET 88,8; vượt Qwen3.8-27B 10/12; nguy cơ lẫn hệ chữ.[7][13] |
| Gemma 4 31B IT | **mở (Apache 2.0)** | không có dòng MQM | $0 (tự vận hành) | Tốt nhất trong bài đo 40 hệ thống; > DeepL; ~20 GiB RAM.[14] |
| Gemma 4 26B-A4B | **mở (Apache 2.0)** | không có dòng MQM | $0 | Điểm FLORES+ mở tốt nhất (89,19); bền với lượng tử hóa.[13] |
| Qwen3.8-27B | mở (Apache 2.0) | không có dòng MQM | $0 | Dense 27B; bị Qwen4 thay thế nhưng nhẹ để chạy hơn.[7] |

Lưu ý: điểm MQM của Lingo.dev do AI chấm (hội đồng 22 mô hình, gồm tự chấm; thiên lệch tự chấm ~+2 điểm; top 4 không đổi) — nên xem là tín hiệu mạnh, không phải "chân lý" của người.[1]

## 5. Trọng tâm tiếng Việt

**Vị trí của tiếng Việt (Lingo.dev, 11/2026; 25 ngôn ngữ):** MQM trung vị của tiếng Việt qua các mô hình là **96,06** — mức trung bình khá: trên Thái (95,91), Nhật (95,88), Hàn (95,35); dưới Đức (96,19), Pháp (96,77), Tây Ban Nha (97,20). Khoảng cách giữa mô hình tốt nhất và kém nhất ở tiếng Việt ở mức vừa phải (nhỏ hơn nhiều so với khoảng cách 48 điểm của tiếng Swahili). Riêng tiếng Việt: **GPT-6.2 Astra 98,50** (tốt nhất; $109/triệu từ nguồn) so với **GPT-6.2 Sol 98,38 với $27 — chênh 0,12 điểm nhưng chỉ bằng 1/4 chi phí**. Muse Ember (Meta) đạt 85,06 ở tiếng Việt, gần cuối bảng. Fable 5.2 cải thiện +1,97 so với Fable 5.1 ở tiếng Việt.[1]

**Tuân thủ đầy đủ Anh→Việt (Intento, 10/2026).** Bài đo của Intento (57 mô hình/công cụ; tiếng Việt có ở 38/62 hệ thống; xếp loại "tài nguyên cao") kiểm tra 10 yêu cầu — chất lượng MQM, giọng điệu (văn phong trang trọng "quý vị"), thẻ HTML, toàn vẹn Unicode, quy ước địa phương hóa, JSON hợp lệ, khoảng trắng, trung lập giới. Kết quả:[21]
- Chỉ **hai giải pháp một bước đạt tất cả yêu cầu Cơ bản, Tiêu chuẩn và Nâng cao**: Claude **Opus 4.8** ($16,82/triệu ký tự; 13,8 lỗi có trọng số/1.000 từ; 67 giây/1.000 từ) và Claude **Fable 5** ($33,56/triệu; cùng tỷ lệ lỗi; 68 giây). Cả hai đạt 100% trung lập giới ở các câu nhắc tới người mà không cần agent phụ trợ.[21]
- **Suýt đạt nhưng trượt chất lượng:** Gemini 3.5 Flash và Gemini 3.1 Pro Preview đạt giọng điệu/thẻ/định dạng nhưng trung bình 22,1 lỗi có trọng số/1.000 từ (ngưỡng: 20).[21]
- **Chỉ số tự động tốt nhất ≠ đạt chuẩn:** DeepL Next Gen đứng #1 cả COMET-Kiwi lẫn MetricX cho tiếng Việt nhưng trượt chất lượng tổng quát, giọng điệu, thẻ và định dạng.[21]
- **Các giải pháp thời gian thực đều trượt chất lượng** (23,4–69,9 lỗi có trọng số/1.000 từ). Nếu cần Anh→Việt dưới 2 giây, hiện tại bạn phải đánh đổi chuẩn chất lượng.[21]

**Độ tự nhiên/văn phong (ByLiem, 11/2026; các mô hình trọng số mở).** Với câu hỏi "người Việt trong tình huống đó sẽ thốt ra câu gì" (60 đề thường nhật, 3 tiêu chí: đúng ý, đúng thái độ, tự nhiên): giám khảo AI xếp **Nemotron 3 Ultra #1** (3,61/5), sau đó là gpt-oss-120b và Qwen3.8-27B; người chấm mù lại chọn **gpt-oss-120b #1** (thắng 56,4%) và xếp Nemotron 3 Ultra cuối (39,1%). Mức đồng thuận AI–người là 61,5% tổng thể (80,6% ở các cặp chênh rõ). Qwen3.8-27B mắc lỗi văn phong tiếng Việt (ví dụ một câu bị chấm 1,17/5 vì dùng đại từ suồng sã "mày/tao" trong ngữ cảnh thân thiện). Gemma 4 31B chưa đo được (nhà cung cấp quá tải). Kết luận: **chọn đại từ nhân xưng và sắc thái lịch sự là chỗ LLM hay sai nhất trong tiếng Việt** — mọi quy trình tiếng Việt nên có hướng dẫn giọng điệu và bước duyệt.[22]

**Dữ liệu tiếng Việt khác:** WMT26 có hướng Séc→Việt trong 23 hướng — GPT-5.5 đạt 89,5 cESA, còn biên tập lại bản dịch máy (post-edit) của người đạt 90,6 (so với 87,4 khi dịch từ đầu); tức với Séc→Việt, post-edit là cách tiếp cận mạnh nhất. Benchmark VIVID (LREC 2026) ghi nhận "khoảng trống ngôn ngữ hình ảnh" (thành ngữ, cách nói văn hóa) của tiếng Việt ở các mô hình hiện tại. Trong thử nghiệm Trung↔Đông Nam Á, Việt→Trung gần hòa giữa Gemma 4 12B và Qwen3.5-9B (41,56 so với 40,74 BLEU).[20][23]

**Danh sách gợi ý cho tiếng Việt (12/2026):**
- Chất lượng tối đa: **GPT-6.2 Astra** (98,50 tiếng Việt) — đắt; chỉ dùng cho nội dung quan trọng.
- Đáng tiền nhất: **GPT-6.2 Sol** (98,38 với ~$27/triệu từ) — khuyến nghị mặc định cho khối lượng lớn.
- Hệ sinh thái Google: **Gemini 4 Carbon** (MQM tốt nhất của Google; ~$2,66/100 bản dịch).
- Quy trình cần tuân thủ đầy đủ: **Claude Opus 4.8** (họ giải pháp duy nhất đạt mọi yêu cầu Anh→Việt trong bài đo Intento).
- Tự vận hành: **Gemma 4 31B IT** (tốt nhất trong nhóm mở cục bộ) hoặc **Gemma 4 12B/26B-A4B**; thêm bảng thuật ngữ tiếng Việt và hướng dẫn văn phong; cảnh giác lỗi lẫn hệ chữ của Qwen4 nếu dùng cho tiếng Việt.

## 6. Cập nhật về hiệu quả (chi phí & tốc độ)

- **Chi phí trên mỗi điểm chất lượng đang sụp giảm.** Ở 20/25 ngôn ngữ, một mô hình kém mô hình dẫn đầu dưới 0,5 điểm MQM chỉ tốn bằng một phần ba trở xuống; tiếng Việt: Astra $109 so với Sol $27 mỗi triệu từ nguồn cho 0,12 điểm chênh lệch.[1]
- **Chi phí cả bộ test WMT26 (giá 7/2026):** Gemini 3.1 Pro $251,70; GPT-5.5 $133,50; DeepSeek V4 Pro $41,50; Tiny Aya Global $3,90 — khoảng cách ~60 lần như báo cáo chính đã ghi vẫn tồn tại.[20]
- **Thay đổi giá Gemini 4:** Carbon và Argon tăng gấp đôi lên $4/$20 mỗi 1M token từ 1/12/2026; Hydrogen giữ bậc miễn phí; batch bằng nửa giá.[15][17]
- **Tốc độ/bộ nhớ cục bộ (MacBook M6, 32 GiB):** Hy-MT2 7B: 1,54 giây/câu, 6,55 GiB; Hy-MT2 30B-A3B (MoE): 0,83 giây, 18,49 GiB; Index-Translate 9B: 1,56 giây, 11,62 GiB; Index-Translate 35B-A3B preview: 0,96 giây, 18,37 GiB. Một mô hình chuyên dịch 7B ngang bằng mô hình tổng quát 31B về COMET với 1/3 bộ nhớ và nhanh gấp 3,5 lần — các mô hình chuyên dụng nhỏ đã "bão hòa" quanh 2–8B tham số.[14]
- **Lượng tử hóa:** Gemma 4 chịu INT4 tốt (bản trộn: −0,06 COMET); Qwen4 W4A16 mất 0,4–0,6.[13]
- **Suy luận không giúp dịch tốt hơn** (Lingo: tương quan −0,34 giữa tỷ lệ token suy luận và điểm số); một số mô hình mới (Gemini 4 Neon 51,7%, Hydrogen 30,6%) đốt lượng lớn token đầu ra cho suy luận dù được yêu cầu tối thiểu — chi phí phải trả mà không có chất lượng tương xứng.[1]

## 7. Những thay đổi trong khuyến nghị (so với báo cáo chính)

1. **Nâng cấp tầng trọng số mở:** Gemma 4 (31B/26B-A4B/12B) và thế hệ Qwen4 nay là lựa chọn tự vận hành đáng tin, không còn chỉ là phương án "vì quyền riêng tư" — Gemma 4 31B vượt DeepL trong thử nghiệm độc lập. Cho laptop: Gemma 4 31B cho chất lượng; các mô hình chuyên dụng nhỏ Hy-MT2/PLaMo/Index-Translate cho tốc độ/bộ nhớ.[13][14]
2. **Giữ nguyên nguyên tắc "mới nhất ≠ tốt nhất":** hãy A/B đúng phiên bản mới trên ngôn ngữ của bạn (GPT-6.2 Sol thoái bộ ở 7 ngôn ngữ; Gemini 4 Hydrogen dưới Argon; Qwen4 lẫn hệ chữ). Đừng nâng phiên bản mà không có bài test đối chiếu.[1][8]
3. **Với tiếng Việt:** mặc định GPT-6.2 Sol (đáng tiền) / GPT-6.2 Astra (chất lượng tối đa) / Gemini 4 Carbon (Google); dùng Claude Opus 4.8 cho quy trình cần tuân thủ đầy đủ; đầu tư bảng thuật ngữ tiếng Việt + hướng dẫn đại từ nhân xưng vì lỗi lịch sự/đại từ là điểm yếu số một của LLM ở tiếng Việt; tự vận hành Gemma 4 nếu cần riêng tư.[1][21][22]
4. **Kiến trúc pipeline không đổi, nhưng nay rẻ hơn:** ghép ngữ cảnh → mô hình phù hợp → QA tự động → duyệt người có trọng tâm. Thế hệ mới làm bước 2 (chọn mô hình) rẻ hơn và "cục bộ" hơn, nhưng bước 1 và 3 vẫn quyết định kết quả — lỗi độ chính xác vẫn chiếm 41% tổng số lỗi bị đánh dấu ngay cả ở mô hình tốt nhất.[1][5]
5. **Theo dõi các mô hình chuyên dụng:** Hy-MT3 (Tencent, 11/2026) mở rộng lên 102 ngôn ngữ với mức giảm lỗi lớn (tự công bố); PLaMo 3 và Index-Translate mạnh ở các cặp tiếng châu Á. Nên đo lại mỗi quý.[14][20]

---

## 8. Nguồn

1. Lingo.dev — LLM Translation Benchmark, Edition 2 (22 mô hình, 25 ngôn ngữ gồm tiếng Việt; dữ liệu 11/2026) — https://lingo.dev/en/benchmarks/llm-translation-quality-edition-2
2. Slator — Lingo.dev Benchmark: Pricier LLMs Not Always Best Translators — https://slator.com/lingo-dev-llm-translation-benchmark
3. Lingo.dev — LLM Translation Benchmark, Edition 1 (10/2026) — https://lingo.dev/en/benchmarks/llm-translation-edition-1
4. Google — Gemma 4: Our most capable open models to date (2/4/2026) — https://blog.google/innovation-and-ai/technology/developers-tools/gemma-4/
5. Google — Gemma 4 model card — https://gemma.ai/models/gemma-4/model-card/
6. Hugging Face — Welcome Gemma 4: Frontier multimodal intelligence on device — https://huggingface.co/blog/gemma4
7. ClaudeGPT.si — Qwen 4 vs 3.8: specs, benchmarks and license compared — https://claudegpt.si/news/qwen-4-vs-qwen-3-8
8. Entrim — Qwen 4 35B-A3B vs Qwen 3.8 27B: 75% cheaper per task, one catch — https://entrim.ai/blog/qwen-4-35b-a3b-vs-qwen-3-8-27b
9. GLM5.app — Qwen 4 vs Qwen 3.8: Replace 27B or Flash-Next? — https://glm5.app/blog/qwen-4-vs-qwen-3-8
10. DataStudios — Qwen4-Max vs Qwen3.8-Max: Pricing, Benchmarks and Cost per Task — https://datastudios.org/post/qwen4-max-vs-qwen3-8-max-comparison
11. Rhein Industries — Nghiên cứu Qwen4-35B-A3B đa ngôn ngữ (20 ngôn ngữ, 10 hệ chữ) — https://github.com/Rhein-Industries/qwen4-multilingual-policy-study
12. Rhein Industries — Qwen4-35B-A3B-EuroPolyglot adapter card — https://huggingface.co/RheinIndustries/Qwen4-35B-A3B-EuroPolyglot-QSA-Shared-PLE
13. darkaIO — FLORES+ translation results for Gemma 4 quantizations and Qwen4 — https://huggingface.co/datasets/darkaIO/flores-plus-translation-eval
14. Towards Data Science — I Tested 40 Translation Systems. Local LLMs Kept Up Until the Hard Cases (11/12/2026) — https://towardsdatascience.com/i-tested-40-translation-systems-local-llms-kept-up-until-the-hard-cases/
15. HoneyHive — Gemini 4 models — https://www.honeyhive.ai/learn/gemini-4
16. Google — Introducing Gemini 4 Neon — https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-neon/
17. Abuango — Choosing Between Gemini 4 Hydrogen, Neon, Carbon and Argon — https://abuango.me/blog/choosing-between-gemini-4-models/
18. Plotly — Gemini 4 Neon vs Carbon vs Hydrogen vs Claude and GPT Tiers (2026) — https://plotly.com/blog/gemini-4-neon-vs-carbon-vs-hydrogen/
19. SourceLibrary — Gemini 4 Argon as a translator: 365-page set vs 3.8 Flash CLI and production (15/10/2026) — https://github.com/Embassy-of-the-Free-Mind/sourcelibrary-v2/issues/6750
20. 1-StopAsia — AI Translation for Asian Languages: 2026 research brief — https://www.1stopasia.com/blog/wp-content/uploads/articles-download/1-StopAsia-Research-Asian-languages-and-AI-Translation.pdf
21. Intento — English to Vietnamese AI translation quality, cost and speed (2026) — https://inten.to/state-of-translation-automation/languages/english-to-vietnamese-translation.html
22. ByLiem — Model AI nào nói tiếng Việt tự nhiên nhất: Vietnamese AI Benchmark (19/11/2026) — https://byliem.com/ai-models/vietnamese
23. LREC 2026 — VIVID: A Culturally Grounded Benchmark Exposing the Figurative Language Gap in Vietnamese NLP — https://aclanthology.org/2026.lrec-1.422.pdf
24. WMT26 — Findings of the Shared Task on Automated Translation Quality Evaluation Systems — https://aclanthology.org/2026.wmt-main.49.pdf
25. WMT26 — Findings of the General Machine Translation Shared Task — https://aclanthology.org/2026.wmt-main.48.pdf
26. Zenodo — MQM Quality Evaluation of TranslateGemma (2/2026) — https://doi.org/10.5281/zenodo.19046448
27. DataCamp — Qwen3.8-Flash-Next: Features, Benchmarks, and Pricing — https://datacamp.com/blog/qwen3-8-flash-next

*Hết bản cập nhật. Các tệp đồng hành: báo cáo chính `llm-translation-tools-report.md`; bản tiếng Anh của bản cập nhật này: `update-2026-12-newest-models.md`.*
