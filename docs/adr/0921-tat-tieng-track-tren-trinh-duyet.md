# 0921. Tắt tiếng từng track (F70): trộn trên trình duyệt

- Trạng thái: chấp nhận
- Phạm vi: web/src/user/components/Editor/{trackMixer.ts, usePlayback.ts, TrackTimeline.tsx}

## Bối cảnh

F70 và mục GET …/segments/{seg_id}/audio ghi: mỗi track nhân vật trên dòng thời gian phát câu của nhân vật đó
(kind=source, kind=tts khi đã có giọng Việt), track Âm thanh nền phát outputs/background, tắt tiếng chỉ đổi ở
trình phát. Nhưng kind=source cắt từ audio gốc (có cả nhạc nền), nên phát nó cùng outputs/background thì nhạc nền
bị gấp đôi và tắt Âm thanh nền không làm mất nhạc.

## Quyết định

- Khi không track nào tắt, video phát tiếng của chính nó (khớp nhất, không tải thêm gì).
- Khi có track tắt, video im tiếng và trình trộn (TrackMixer) phát thay: outputs/background bám theo thời điểm video
  (lệch quá 0,35 giây thì tua lại); mỗi nhân vật phát câu đang nói. Với tiếng gốc, câu dùng kind=vocals (cắt từ
  stems/vocals.wav, không có nhạc nền); với tiếng Việt (video đã xong, chọn "Tiếng Việt") dùng kind=tts của câu đã
  có giọng, phát từ đầu câu.
- Nghe riêng một câu trong câu đang mở vẫn dùng kind=source (lời gốc đúng như trong phim) và kind=tts.
- Sóng của track Âm thanh nền chỉ để nhìn (aria-hidden), không phải số đo âm lượng thật.

## Hệ quả

Trộn trên trình duyệt có thể lệch vài chục mili giây so với video; đủ cho việc nghe thử. Không ghi gì vào job.
