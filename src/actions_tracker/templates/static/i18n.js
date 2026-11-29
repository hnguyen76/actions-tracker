(function (root, factory) {
  "use strict";
  const api = factory(root || {});
  if (root) root.ActionsI18n = api;
  if (typeof module === "object" && module.exports) module.exports = { ...api, createI18n: factory };
})(typeof globalThis !== "undefined" ? globalThis : this, function createI18n(root) {
  "use strict";

  const STORAGE_KEY = "actions-language";
  const LOCALES = Object.freeze(["vi", "en", "zh", "es", "hi", "ko"]);
  const TAGS = Object.freeze({ vi: "vi-VN", en: "en-US", zh: "zh-CN", es: "es-ES", hi: "hi-IN", ko: "ko-KR" });
  const NAMES = Object.freeze({ vi: "Tiếng Việt", en: "English", zh: "中文", es: "Español", hi: "हिन्दी", ko: "한국어" });

  // Source phrase -> [English, Simplified Chinese, Spanish, Hindi, Korean]. Vietnamese is the source itself.
  // Keeping phrases as keys lets the large existing dashboard move to i18n incrementally.
  const rows = {
    "Kèo sắp tới": ["Upcoming picks", "即将开始", "Próximas jugadas", "आगामी पिक्स", "예정 픽"],
    "Kèo 2H": ["Second-half picks", "下半场投注", "Jugadas del segundo tiempo", "दूसरे हाफ के पिक्स", "후반전 픽"],
    "Quy tắc": ["Rules", "规则", "Reglas", "नियम", "규칙"],
    "Kèo đã qua": ["Past picks", "历史投注", "Jugadas pasadas", "पिछले पिक्स", "지난 픽"],
    "Bảng xếp hạng": ["Standings", "排名", "Clasificación", "स्टैंडिंग", "순위"],
    "Lượt xem": ["Traffic", "流量", "Tráfico", "ट्रैफ़िक", "트래픽"],
    "Bóng đá": ["Soccer", "足球", "Fútbol", "फ़ुटबॉल", "축구"],
    "Biểu đồ kèo": ["Pick charts", "投注图表", "Gráficos", "पिक चार्ट", "픽 차트"],
    "Đám đông": ["Consensus", "共识", "Consenso", "सहमति", "컨센서스"],
    "Chuyên gia": ["Experts", "专家", "Expertos", "विशेषज्ञ", "전문가"],
    "Xu hướng": ["Trends", "趋势", "Tendencias", "रुझान", "추세"],
    "Dữ liệu mùa": ["Season data", "赛季数据", "Datos de temporada", "सीज़न डेटा", "시즌 데이터"],
    "NBA nhiều picks": ["NBA most picked", "NBA 热门投注", "NBA más elegidos", "NBA लोकप्रिय पिक्स", "NBA 인기 픽"],
    "Tổng kết mùa": ["Season review", "赛季总结", "Resumen de temporada", "सीज़न समीक्षा", "시즌 요약"],
    "Dự báo thắng": ["Win forecast", "胜率预测", "Pronóstico de victoria", "जीत का पूर्वानुमान", "승리 예측"],
    "Giải": ["League", "联赛", "Liga", "लीग", "리그"],
    "Loại kèo": ["Market", "盘口", "Mercado", "मार्केट", "마켓"],
    "Khoảng thời gian": ["Time range", "时间范围", "Periodo", "समय सीमा", "기간"],
    "Tất cả": ["All", "全部", "Todos", "सभी", "전체"],
    "7 ngày": ["7 days", "7天", "7 días", "7 दिन", "7일"],
    "30 ngày": ["30 days", "30天", "30 días", "30 दिन", "30일"],
    "90 ngày": ["90 days", "90天", "90 días", "90 दिन", "90일"],
    "Toàn bộ": ["All time", "全部时间", "Todo el tiempo", "सभी समय", "전체 기간"],
    "Lọc": ["Filter", "筛选", "Filtrar", "फ़िल्टर", "필터"],
    "Mở bộ lọc": ["Open filters", "打开筛选", "Abrir filtros", "फ़िल्टर खोलें", "필터 열기"],
    "Đóng bộ lọc": ["Close filters", "关闭筛选", "Cerrar filtros", "फ़िल्टर बंद करें", "필터 닫기"],
    "bộ lọc đang dùng": ["active filters", "个筛选条件", "filtros activos", "सक्रिय फ़िल्टर", "활성 필터"],
    "Tin thể thao mới nhất": ["Latest sports news", "最新体育新闻", "Últimas noticias deportivas", "नवीनतम खेल समाचार", "최신 스포츠 뉴스"],
    "Kèo hôm nay": ["Today's picks", "今日投注", "Jugadas de hoy", "आज के पिक्स", "오늘의 픽"],
    "Kèo hiệp hai": ["Second-half picks", "下半场投注", "Segundo tiempo", "दूसरे हाफ के पिक्स", "후반전 픽"],
    "Bảng xếp hạng & Playoff": ["Standings & playoffs", "排名与季后赛", "Clasificación y playoffs", "स्टैंडिंग और प्लेऑफ़", "순위 및 플레이오프"],
    "Lượt xem site": ["Site traffic", "网站流量", "Tráfico del sitio", "साइट ट्रैफ़िक", "사이트 트래픽"],
    "Biểu đồ từng kèo": ["Pick-by-pick chart", "逐场投注图", "Gráfico jugada por jugada", "हर पिक का चार्ट", "픽별 차트"],
    "Dữ liệu cả mùa": ["Full-season data", "完整赛季数据", "Datos de toda la temporada", "पूरे सीज़न का डेटा", "전체 시즌 데이터"],
    "Tổng kết cách của bạn": ["Your method review", "你的策略总结", "Resumen de tu método", "आपकी रणनीति की समीक्षा", "내 전략 요약"],
    "Dự báo xác suất": ["Probability forecast", "概率预测", "Pronóstico de probabilidad", "संभाव्यता पूर्वानुमान", "확률 예측"],
    "Cách đọc": ["How to read", "如何阅读", "Cómo leer", "कैसे पढ़ें", "읽는 방법"],
    "Chưa có dữ liệu": ["No data yet", "暂无数据", "Aún no hay datos", "अभी डेटा नहीं है", "아직 데이터 없음"],
    "Dữ liệu cũ hơn 24 giờ": ["Data is over 24 hours old", "数据已超过24小时", "Los datos tienen más de 24 horas", "डेटा 24 घंटे से पुराना है", "데이터가 24시간 이상 지났습니다"],
    "Chất lượng dữ liệu": ["Data quality", "数据质量", "Calidad de datos", "डेटा गुणवत्ता", "데이터 품질"],
    "Tóm tắt các kèo đang live": ["Live picks summary", "实时投注摘要", "Resumen de jugadas en vivo", "लाइव पिक्स सारांश", "라이브 픽 요약"],
    "Đang đá": ["Live", "进行中", "En vivo", "लाइव", "라이브"],
    "Chờ kết quả": ["Awaiting result", "等待结果", "Esperando resultado", "नतीजे की प्रतीक्षा", "결과 대기"],
    "Đang cập nhật": ["Updating", "更新中", "Actualizando", "अपडेट हो रहा है", "업데이트 중"],
    "Đang quét…": ["Refreshing…", "刷新中…", "Actualizando…", "रीफ़्रेश हो रहा है…", "새로고침 중…"],
    "Quét sau {time}": ["Refresh in {time}", "{time} 后刷新", "Actualizar en {time}", "{time} में रीफ़्रेश", "{time} 후 새로고침"],
    "Cập nhật {time}": ["Updated {time}", "更新于 {time}", "Actualizado {time}", "{time} पर अपडेट", "{time} 업데이트"],
    "Thắng": ["Win", "赢", "Ganada", "जीत", "승"],
    "Thua": ["Loss", "输", "Perdida", "हार", "패"],
    "Hòa": ["Push", "走盘", "Nula", "पुश", "푸시"],
    "Đang thắng": ["Winning", "领先", "Ganando", "जीत रहा है", "이기는 중"],
    "Đang thua": ["Losing", "落后", "Perdiendo", "हार रहा है", "지는 중"],
    "Đặt": ["Bet", "下注", "Apostar", "बेट", "베팅"],
    "Bỏ qua": ["Skip", "跳过", "Omitir", "छोड़ें", "건너뛰기"],
    "Theo": ["Follow", "跟随", "Seguir", "फ़ॉलो", "따르기"],
    "Ngược": ["Fade", "反向", "Ir en contra", "विपरीत", "반대"],
    "Theo dõi": ["Track", "观察", "Observar", "नज़र रखें", "관찰"],
    "Cách của bạn": ["Your method", "你的策略", "Tu método", "आपकी रणनीति", "내 전략"],
    "Theo bên đông": ["Follow the majority", "跟随多数", "Seguir a la mayoría", "बहुमत को फ़ॉलो करें", "다수 따르기"],
    "Đánh ngược": ["Fade the majority", "反向多数", "Ir contra la mayoría", "बहुमत के विरुद्ध", "다수 반대"],
    "Chưa đủ mẫu": ["Not enough data", "样本不足", "Muestra insuficiente", "पर्याप्त नमूना नहीं", "표본 부족"],
    "Tránh": ["Avoid", "避开", "Evitar", "बचें", "피하기"],
    "Tín hiệu": ["Signals", "信号", "Señales", "संकेत", "신호"],
    "Kết quả": ["Result", "结果", "Resultado", "नतीजा", "결과"],
    "Giờ đá": ["Start time", "开赛时间", "Hora", "शुरू होने का समय", "시작 시간"],
    "Trận": ["Matchup", "对阵", "Partido", "मैच", "경기"],
    "Kèo": ["Market", "盘口", "Mercado", "मार्केट", "마켓"],
    "Đặt bên": ["Pick", "选择", "Selección", "पिक", "선택"],
    "Vì sao": ["Why", "原因", "Motivo", "कारण", "이유"],
    "Expert": ["Experts", "专家", "Expertos", "विशेषज्ञ", "전문가"],
    "Picks": ["Picks", "选择", "Selecciones", "पिक्स", "픽"],
    "Tỷ lệ": ["Rate", "比率", "Tasa", "दर", "비율"],
    "Tỷ lệ thắng": ["Win rate", "胜率", "Tasa de victoria", "जीत दर", "승률"],
    "Tỷ lệ thua": ["Loss rate", "负率", "Tasa de derrota", "हार दर", "패율"],
    "Số trận": ["Games", "场次", "Partidos", "मैच", "경기 수"],
    "Thắng–thua": ["Record", "战绩", "Récord", "रिकॉर्ड", "기록"],
    "Units": ["Units", "单位", "Unidades", "यूनिट", "유닛"],
    "Lợi nhuận": ["Profit", "利润", "Beneficio", "लाभ", "수익"],
    "Mẫu": ["Sample", "样本", "Muestra", "नमूना", "표본"],
    "Ngày": ["Date", "日期", "Fecha", "तारीख", "날짜"],
    "Tuần": ["Week", "周", "Semana", "सप्ताह", "주"],
    "Mùa": ["Season", "赛季", "Temporada", "सीज़न", "시즌"],
    "Đội": ["Team", "球队", "Equipo", "टीम", "팀"],
    "Điểm": ["Score", "比分", "Marcador", "स्कोर", "점수"],
    "Trạng thái": ["Status", "状态", "Estado", "स्थिति", "상태"],
    "Đội nhà": ["Home", "主队", "Local", "होम", "홈"],
    "Đội khách": ["Away", "客队", "Visitante", "अवे", "원정"],
    "Spread": ["Spread", "让分", "Hándicap", "स्प्रेड", "스프레드"],
    "Total": ["Total", "大小分", "Total", "टोटल", "토탈"],
    "Moneyline": ["Moneyline", "独赢", "Ganador", "मनीलाइन", "머니라인"],
    "Hôm nay": ["Today", "今天", "Hoy", "आज", "오늘"],
    "Ngày mai": ["Tomorrow", "明天", "Mañana", "कल", "내일"],
    "Trong tuần": ["Weekdays", "工作日", "Entre semana", "कार्यदिवस", "평일"],
    "Cuối tuần": ["Weekend", "周末", "Fin de semana", "सप्ताहांत", "주말"],
    "Mon–Fri": ["Mon–Fri", "周一至周五", "Lun–Vie", "सोम–शुक्र", "월–금"],
    "Sat–Sun": ["Sat–Sun", "周六至周日", "Sáb–Dom", "शनि–रवि", "토–일"],
    "Cả tuần": ["Full week", "整周", "Toda la semana", "पूरा सप्ताह", "전체 주"],
    "Cả mùa": ["Full season", "整个赛季", "Toda la temporada", "पूरा सीज़न", "전체 시즌"],
    "LIVE SUMMARY": ["LIVE SUMMARY", "实时摘要", "RESUMEN EN VIVO", "लाइव सारांश", "라이브 요약"],
    "Kết quả hôm nay": ["Today's results", "今日结果", "Resultados de hoy", "आज के नतीजे", "오늘의 결과"],
    "Chưa có game nào được chấm hôm nay.": ["No games have been graded today.", "今天尚无已结算比赛。", "Aún no hay partidos calificados hoy.", "आज अभी कोई मैच ग्रेड नहीं हुआ।", "오늘 채점된 경기가 없습니다."],
    "{count} trận": ["{count} games", "{count} 场", "{count} partidos", "{count} मैच", "{count}경기"],
    "{count} kèo": ["{count} picks", "{count} 个投注", "{count} jugadas", "{count} पिक्स", "{count}개 픽"],
    "{wins} thắng – {losses} thua": ["{wins} wins – {losses} losses", "{wins} 胜 – {losses} 负", "{wins} ganadas – {losses} perdidas", "{wins} जीत – {losses} हार", "{wins}승 – {losses}패"],
    "Đặt {count} kèo · tổng {units} unit": ["Bet {count} picks · {units} units total", "投注 {count} 场 · 共 {units} 单位", "Apostar {count} jugadas · {units} unidades en total", "{count} पिक्स पर बेट · कुल {units} यूनिट", "{count}개 베팅 · 총 {units}유닛"],
    "Không có kèo đủ điều kiện": ["No qualifying picks", "没有符合条件的投注", "No hay jugadas válidas", "कोई योग्य पिक नहीं", "조건을 충족한 픽 없음"],
    "Chưa có trận nào đang đá": ["No games are live", "暂无进行中的比赛", "No hay partidos en vivo", "कोई लाइव मैच नहीं", "라이브 경기 없음"],
    "Phong độ": ["Form", "状态", "Forma", "फ़ॉर्म", "폼"],
    "Chuỗi thắng": ["Win streak", "连胜", "Racha ganadora", "जीत की लड़ी", "연승"],
    "Chuỗi thua": ["Losing streak", "连败", "Racha perdedora", "हार की लड़ी", "연패"],
    "Đang xanh": ["Profitable", "盈利", "Rentable", "लाभ में", "수익 중"],
    "Đang đỏ": ["Unprofitable", "亏损", "En pérdidas", "घाटे में", "손실 중"],
    "Bình thường": ["Neutral", "中性", "Neutral", "तटस्थ", "중립"],
    "Khả năng vào playoff": ["Playoff probability", "季后赛概率", "Probabilidad de playoffs", "प्लेऑफ़ संभावना", "플레이오프 확률"],
    "Seed hiện tại": ["Current seed", "当前种子", "Posición actual", "वर्तमान सीड", "현재 시드"],
    "Dự báo cuối mùa": ["End-of-season forecast", "赛季末预测", "Pronóstico final", "सीज़न-अंत पूर्वानुमान", "시즌 종료 예측"],
    "Không đổi": ["No change", "不变", "Sin cambio", "कोई बदलाव नहीं", "변동 없음"],
    "Nguồn": ["Source", "来源", "Fuente", "स्रोत", "출처"],
    "Mở chi tiết": ["Open details", "展开详情", "Abrir detalles", "विवरण खोलें", "상세 열기"],
    "Đóng chi tiết": ["Close details", "关闭详情", "Cerrar detalles", "विवरण बंद करें", "상세 닫기"],
    "Giao diện sáng": ["Light theme", "浅色主题", "Tema claro", "लाइट थीम", "라이트 테마"],
    "Giao diện tối": ["Dark theme", "深色主题", "Tema oscuro", "डार्क थीम", "다크 테마"],
    "Chuyển sang giao diện sáng": ["Switch to light theme", "切换到浅色主题", "Cambiar a tema claro", "लाइट थीम पर जाएँ", "라이트 테마로 전환"],
    "Chuyển sang giao diện tối": ["Switch to dark theme", "切换到深色主题", "Cambiar a tema oscuro", "डार्क थीम पर जाएँ", "다크 테마로 전환"],
    "Ngôn ngữ": ["Language", "语言", "Idioma", "भाषा", "언어"],
    "Chọn ngôn ngữ": ["Select language", "选择语言", "Seleccionar idioma", "भाषा चुनें", "언어 선택"],
    "Quyết định": ["Decision", "决策", "Decisión", "निर्णय", "결정"],
    "Đang đá & chờ kết quả": ["Live & awaiting results", "进行中及等待结果", "En vivo y esperando resultados", "लाइव और नतीजों की प्रतीक्षा", "라이브 및 결과 대기"],
    "Kèo consensus khác — bỏ qua": ["Other consensus picks — skip", "其他共识投注 — 跳过", "Otras jugadas de consenso — omitir", "अन्य सहमति पिक्स — छोड़ें", "기타 컨센서스 픽 — 건너뛰기"],
    "Spread đổi từ được cộng điểm sang chấp điểm": ["Spread moved from underdog to favorite", "让分从受让转为让分", "El spread pasó de no favorito a favorito", "स्प्रेड अंडरडॉग से फ़ेवरेट हो गया", "스프레드가 언더독에서 우세 팀으로 전환"],
    "line đầu S21 thấy → hiện tại": ["first line seen by S21 → current", "S21 首次记录盘口 → 当前", "primera línea vista por S21 → actual", "S21 की पहली देखी लाइन → मौजूदा", "S21 최초 확인 라인 → 현재"],
    "Prime game · khung giờ nhiều người xem": ["Prime game · high-viewership window", "焦点比赛 · 高收视时段", "Partido estelar · horario de mayor audiencia", "प्राइम गेम · अधिक दर्शकों वाला समय", "프라임 경기 · 시청자 많은 시간대"],
    "NFL: cửa sổ quốc gia chiều/tối · NCAAF: tối Fri–Sat · NBA: từ 8 PM ET. Lịch sử dùng đúng cách Mon–Fri theo, Sat–Sun ngược.": ["NFL: national afternoon/night windows · NCAAF: Fri–Sat nights · NBA: from 8 PM ET. History applies the method exactly: follow Mon–Fri, fade Sat–Sun.", "NFL：全国转播下午/晚间时段 · NCAAF：周五至周六晚间 · NBA：美东时间晚 8 点后。历史严格按此方法统计：周一至周五跟随，周六至周日反向。", "NFL: ventanas nacionales de tarde/noche · NCAAF: noches de vie.–sáb. · NBA: desde las 8 p. m. ET. El historial aplica exactamente el método: seguir lun.–vie. y contradecir sáb.–dom.", "NFL: राष्ट्रीय दोपहर/रात स्लॉट · NCAAF: शुक्र–शनि रात · NBA: रात 8 बजे ET के बाद। इतिहास में यही तरीका है: सोम–शुक्र फ़ॉलो, शनि–रवि फ़ेड।", "NFL: 전국 중계 오후/야간 · NCAAF: 금–토 야간 · NBA: 미 동부 오후 8시 이후. 기록은 월–금 다수 따르기, 토–일 반대로 정확히 적용합니다."],
    "Kèo sắp tới — side đa số expert đang chọn": ["Upcoming picks — side chosen by most experts", "即将开始 — 多数专家选择的一方", "Próximas jugadas — lado elegido por la mayoría de expertos", "आगामी पिक्स — अधिकतर विशेषज्ञों की चुनी साइड", "예정 픽 — 다수 전문가가 선택한 쪽"],
    "Tất cả trận có picks": ["All games with picks", "所有有投注的比赛", "Todos los partidos con jugadas", "पिक्स वाले सभी मैच", "픽이 있는 모든 경기"],
    "Quy tắc — nhìn nhanh": ["Rules — at a glance", "规则 — 快速查看", "Reglas — resumen", "नियम — एक नज़र में", "규칙 — 한눈에 보기"],
    "Mỗi quy tắc được ghi trước giờ đá rồi mới chấm kết quả.": ["Each rule is recorded before kickoff and graded afterward.", "每条规则都在开赛前记录，赛后再结算。", "Cada regla se registra antes del inicio y se califica después.", "हर नियम खेल शुरू होने से पहले दर्ज होता है और बाद में ग्रेड किया जाता है।", "각 규칙은 경기 전에 기록하고 이후 결과를 채점합니다."],
    "nghĩa là record live hiện có lời; chưa đủ mẫu vẫn chỉ là theo dõi.": ["means the live record is currently profitable; a small sample is still for tracking only.", "表示当前实时战绩盈利；样本不足时仍仅供观察。", "significa que el récord en vivo es rentable; con una muestra pequeña solo se observa.", "का अर्थ है कि लाइव रिकॉर्ड अभी लाभ में है; छोटा नमूना केवल निगरानी के लिए है।", "는 현재 라이브 기록이 수익 중이라는 뜻이며, 표본이 부족하면 관찰용입니다."],
    "Cách pick hiện tại": ["Current pick method", "当前选投注方法", "Método de selección actual", "मौजूदा पिक तरीका", "현재 픽 방식"],
    "theo bên đông.": ["follow the majority.", "跟随多数。", "seguir a la mayoría.", "बहुमत को फ़ॉलो करें।", "다수를 따릅니다."],
    "Từ 29/11, Sat–Sun:": ["From Nov 29, Sat–Sun:", "从 11 月 29 日起，周六至周日：", "Desde el 29/11, sáb.–dom.:", "29/11 से, शनि–रवि:", "11월 29일부터 토–일:"],
    "chỉ theo bên đông khi ≥75% và có ít nhất 5 expert; còn lại không pick.": ["follow the majority only at ≥75% with at least 5 experts; otherwise no pick.", "仅当共识 ≥75% 且至少有 5 位专家时跟随多数；否则不投注。", "seguir a la mayoría solo con ≥75% y al menos 5 expertos; de lo contrario, no apostar.", "केवल ≥75% और कम से कम 5 विशेषज्ञ होने पर बहुमत को फ़ॉलो करें; अन्यथा पिक नहीं।", "75% 이상이고 전문가가 5명 이상일 때만 다수를 따르며, 그 외에는 픽하지 않습니다."],
    "Xem toàn bộ cách của bạn": ["View your full method", "查看完整策略", "Ver tu método completo", "अपनी पूरी रणनीति देखें", "내 전체 방식 보기"],
    "Các quy tắc đang kiểm chứng": ["Rules being validated", "正在验证的规则", "Reglas en validación", "जाँचे जा रहे नियम", "검증 중인 규칙"],
    "Xem bảng kỹ thuật": ["View technical table", "查看技术表", "Ver tabla técnica", "तकनीकी तालिका देखें", "기술 표 보기"],
    "Kèo đang chờ · đã ghi trước giờ đá": ["Pending picks · recorded before kickoff", "待结算投注 · 已在开赛前记录", "Jugadas pendientes · registradas antes del inicio", "लंबित पिक्स · खेल से पहले दर्ज", "대기 중 픽 · 경기 전에 기록됨"],
    "Xem chi tiết kèo chờ": ["View pending-pick details", "查看待结算投注详情", "Ver detalles de jugadas pendientes", "लंबित पिक्स का विवरण देखें", "대기 픽 상세 보기"],
    "Kết quả gần nhất": ["Latest results", "最新结果", "Resultados recientes", "नवीनतम नतीजे", "최근 결과"],
    "Xem toàn bộ kết quả": ["View all results", "查看全部结果", "Ver todos los resultados", "सभी नतीजे देखें", "모든 결과 보기"],
    "Kèo đã qua — nhìn nhanh": ["Past picks — at a glance", "历史投注 — 快速查看", "Jugadas pasadas — resumen", "पिछले पिक्स — एक नज़र में", "지난 픽 — 한눈에 보기"],
    "Các số bên dưới thay đổi theo bộ lọc đang chọn.": ["The figures below change with the selected filters.", "下方数据会随所选筛选条件变化。", "Las cifras cambian según los filtros seleccionados.", "नीचे के आँकड़े चुने गए फ़िल्टर के अनुसार बदलते हैं।", "아래 수치는 선택한 필터에 따라 바뀝니다."],
    "Xem tất cả và biểu đồ": ["View all and chart", "查看全部及图表", "Ver todo y el gráfico", "सभी और चार्ट देखें", "전체 및 차트 보기"],
    "Thắng–thua theo tỷ lệ expert": ["Wins and losses by expert consensus", "按专家共识比例统计胜负", "Ganadas y perdidas por consenso de expertos", "विशेषज्ञ सहमति के अनुसार जीत-हार", "전문가 동의율별 승패"],
    "Kết quả thị trường tại closing line · chưa phải record bet": ["Market results at the closing line · not a betting record", "按收盘盘口计算的市场结果 · 并非投注战绩", "Resultados del mercado con la línea de cierre · no es un récord de apuestas", "क्लोज़िंग लाइन पर मार्केट नतीजे · यह बेटिंग रिकॉर्ड नहीं है", "클로징 라인 기준 시장 결과 · 베팅 기록이 아님"],
    "THEO DÕI": ["TRACKING", "观察中", "EN SEGUIMIENTO", "निगरानी", "관찰 중"],
    "1H ATS thua": ["1H ATS loss", "上半场让分盘输", "Derrota ATS en 1.ª mitad", "पहले हाफ ATS हार", "전반 ATS 패"],
    "ngược 2H": ["fade in 2H", "下半场反向", "ir en contra en 2.ª mitad", "दूसरे हाफ में विपरीत", "후반 반대"],
    "Điểm ESPN · half odds ESPN/BetMGM · quyết định lúc halftime": ["ESPN score · ESPN/BetMGM half odds · decision at halftime", "ESPN 比分 · ESPN/BetMGM 半场赔率 · 中场休息时决策", "Marcador ESPN · cuotas de mitad ESPN/BetMGM · decisión al descanso", "ESPN स्कोर · ESPN/BetMGM हाफ ऑड्स · हाफटाइम पर निर्णय", "ESPN 점수 · ESPN/BetMGM 하프 배당 · 하프타임에 결정"],
    "MẶC ĐỊNH": ["DEFAULT", "默认", "PREDETERMINADA", "डिफ़ॉल्ट", "기본"],
    "Chiến lược đang dùng": ["Active strategy", "当前策略", "Estrategia activa", "सक्रिय रणनीति", "현재 전략"],
    "NFL spread · đội thua ATS 1H bật lại 2H": ["NFL spread · back the 1H ATS loser again in 2H", "NFL 让分 · 下半场继续支持上半场 ATS 输盘球队", "Spread NFL · volver a apoyar en 2.ª mitad al equipo que perdió ATS en la 1.ª", "NFL स्प्रेड · पहले हाफ ATS हारने वाली टीम को दूसरे हाफ में फिर लें", "NFL 스프레드 · 전반 ATS 패배 팀을 후반에 다시 선택"],
    "ĐẶT {stake}u": ["BET {stake}u", "投注 {stake}u", "APOSTAR {stake}u", "{stake}u बेट", "{stake}u 베팅"],
    "ĐỀ XUẤT 2H · ĐẶT {stake}u": ["2H RECOMMENDATION · BET {stake}u", "下半场推荐 · 投注 {stake}u", "RECOMENDACIÓN 2H · APOSTAR {stake}u", "2H सुझाव · {stake}u बेट", "후반 추천 · {stake}u 베팅"],
    "Áp dụng từ {date} · chỉ NFL Spread": ["Effective {date} · NFL spread only", "自 {date} 起生效 · 仅限 NFL 让分", "En vigor desde {date} · solo spread NFL", "{date} से लागू · केवल NFL स्प्रेड", "{date}부터 적용 · NFL 스프레드만"],
    "Backtest": ["Backtest", "回测", "Backtest", "बैकटेस्ट", "백테스트"],
    "Theo dõi thực tế": ["Forward tracking", "实盘跟踪", "Seguimiento en vivo", "फ़ॉरवर्ड ट्रैकिंग", "실전 추적"],
    "Spread: đội thua ATS 1H": ["Spread: the team that lost 1H ATS", "让分：上半场 ATS 输盘球队", "Spread: el equipo que perdió ATS en la 1.ª mitad", "स्प्रेड: पहले हाफ ATS हारने वाली टीम", "스프레드: 전반 ATS 패배 팀"],
    "→ chọn lại chính đội đó bằng line 2H": ["→ back that same team again at the 2H line", "→ 按下半场盘口继续选择同一球队", "→ volver a elegir ese mismo equipo con la línea de 2.ª mitad", "→ उसी टीम को दूसरे हाफ की लाइन पर फिर चुनें", "→ 같은 팀을 후반 라인으로 다시 선택"],
    "Total: 1H Under → 2H Over; 1H Over → 2H Under.": ["Total: 1H Under → 2H Over; 1H Over → 2H Under.", "总分：上半场小分 → 下半场大分；上半场大分 → 下半场小分。", "Total: Under en 1.ª → Over en 2.ª; Over en 1.ª → Under en 2.ª.", "टोटल: पहला हाफ अंडर → दूसरा हाफ ओवर; पहला हाफ ओवर → दूसरा हाफ अंडर।", "토탈: 전반 언더 → 후반 오버; 전반 오버 → 후반 언더."],
    "NBA, NCAAF và Total chỉ theo dõi, không tính là kèo đề xuất. Push hoặc thiếu line 1H/2H thật → không có kèo.": ["NBA, NCAAF and totals are tracking-only, not recommended bets. A push or missing real 1H/2H line means no bet.", "NBA、NCAAF 和总分仅供跟踪，不属于推荐投注。走盘或缺少真实上下半场盘口时不投注。", "NBA, NCAAF y los totales son solo de seguimiento, no apuestas recomendadas. Si hay push o falta una línea real de 1.ª/2.ª mitad, no hay apuesta.", "NBA, NCAAF और टोटल केवल ट्रैकिंग के लिए हैं, सुझाए गए बेट नहीं। पुश या असली 1H/2H लाइन न हो तो कोई बेट नहीं।", "NBA, NCAAF 및 토탈은 추적 전용이며 추천 베팅이 아닙니다. 푸시이거나 실제 전·후반 라인이 없으면 베팅하지 않습니다."],
    "Quy tắc hiệp hai": ["Second-half rules", "下半场规则", "Reglas de la segunda mitad", "दूसरे हाफ के नियम", "후반 규칙"],
    "Kết quả phương pháp hiệp hai": ["Second-half strategy results", "下半场策略结果", "Resultados de la estrategia de segunda mitad", "दूसरे हाफ की रणनीति के नतीजे", "후반 전략 결과"],
    "Kèo đề xuất hôm nay": ["Today's recommended bets", "今日推荐投注", "Apuestas recomendadas de hoy", "आज के सुझाए गए बेट", "오늘의 추천 베팅"],
    "Chỉ NFL Spread thuộc chiến lược mặc định mới là kèo đề xuất 0,5u.": ["Only NFL spreads in the default strategy are 0.5u recommended bets.", "只有默认策略中的 NFL 让分属于 0.5u 推荐投注。", "Solo los spreads NFL de la estrategia predeterminada son apuestas recomendadas de 0,5u.", "डिफ़ॉल्ट रणनीति के केवल NFL स्प्रेड 0.5u सुझाए गए बेट हैं।", "기본 전략의 NFL 스프레드만 0.5u 추천 베팅입니다."],
    "Spread chọn lại chính đội thua ATS hiệp một bằng line 2H thật. Total, NBA và NCAAF chỉ theo dõi nghiên cứu.": ["The spread backs the same team that lost first-half ATS, using a real 2H line. Totals, NBA and NCAAF are research-only.", "让分按真实下半场盘口继续选择上半场 ATS 输盘的同一球队。总分、NBA 和 NCAAF 仅供研究跟踪。", "El spread vuelve a elegir al mismo equipo que perdió ATS en la primera mitad, con una línea 2H real. Totales, NBA y NCAAF son solo de estudio.", "स्प्रेड में पहले हाफ ATS हारने वाली उसी टीम को असली 2H लाइन पर फिर लिया जाता है। टोटल, NBA और NCAAF केवल शोध ट्रैकिंग हैं।", "스프레드는 실제 후반 라인으로 전반 ATS 패배 팀을 다시 선택합니다. 토탈, NBA, NCAAF는 연구용 추적만 합니다."],
    "{live} live · {halftime} halftime · {recommendations} kèo đề xuất": ["{live} live · {halftime} at halftime · {recommendations} recommended bets", "{live} 场进行中 · {halftime} 场中场 · {recommendations} 个推荐投注", "{live} en vivo · {halftime} al descanso · {recommendations} apuestas recomendadas", "{live} लाइव · {halftime} हाफटाइम · {recommendations} सुझाए गए बेट", "라이브 {live}경기 · 하프타임 {halftime}경기 · 추천 {recommendations}개"],
    "Điểm ESPN/WagerHub · 2H WagerHub ưu tiên · ESPN/BetMGM dự phòng": ["ESPN/WagerHub score · WagerHub 2H preferred · ESPN/BetMGM fallback", "ESPN/WagerHub 比分 · 下半场优先 WagerHub · ESPN/BetMGM 备用", "Marcador ESPN/WagerHub · prioridad WagerHub 2H · respaldo ESPN/BetMGM", "ESPN/WagerHub स्कोर · 2H के लिए WagerHub प्राथमिक · ESPN/BetMGM बैकअप", "ESPN/WagerHub 점수 · 후반 WagerHub 우선 · ESPN/BetMGM 대체"],
    "Chưa có trận live": ["No live games", "暂无进行中的比赛", "No hay partidos en vivo", "कोई लाइव मैच नहीं", "라이브 경기 없음"],
    "ĐANG THEO DÕI": ["TRACKING LIVE", "实时跟踪", "SEGUIMIENTO EN VIVO", "लाइव ट्रैकिंग", "실시간 추적"],
    "THEO DÕI — KHÔNG ĐẶT": ["TRACK ONLY — NO BET", "仅跟踪 — 不投注", "SOLO SEGUIMIENTO — NO APOSTAR", "केवल ट्रैक — बेट नहीं", "추적만 — 베팅 안 함"],
    "{pct}% thắng": ["{pct}% win probability", "{pct}% 胜率", "{pct}% de probabilidad de ganar", "{pct}% जीत की संभावना", "승리 확률 {pct}%"],
    "Khả năng thắng ước tính": ["Estimated win probability", "预估胜率", "Probabilidad estimada de ganar", "अनुमानित जीत संभावना", "예상 승리 확률"],
    "Đã khóa lúc halftime · {source}": ["Locked at halftime · {source}", "中场锁定 · {source}", "Bloqueada al descanso · {source}", "हाफटाइम पर लॉक · {source}", "하프타임 고정 · {source}"],
    "1H {team} {line} thua ATS · {source}": ["1H {team} {line} lost ATS · {source}", "上半场 {team} {line} ATS 输盘 · {source}", "1.ª mitad {team} {line} perdió ATS · {source}", "1H {team} {line} ATS हारा · {source}", "전반 {team} {line} ATS 패 · {source}"],
    "PUSH — KHÔNG KÈO": ["PUSH — NO BET", "走盘 — 不投注", "PUSH — SIN APUESTA", "पुश — कोई बेट नहीं", "푸시 — 베팅 없음"],
    "THIẾU LINE": ["MISSING LINE", "缺少盘口", "FALTA LA LÍNEA", "लाइन उपलब्ध नहीं", "라인 없음"],
    "BỎ QUA — THIẾU LINE": ["SKIP — MISSING LINE", "跳过 — 缺少盘口", "OMITIR — FALTA LA LÍNEA", "छोड़ें — लाइन उपलब्ध नहीं", "건너뛰기 — 라인 없음"],
    "CHỜ HALFTIME": ["WAITING FOR HALFTIME", "等待中场", "ESPERANDO EL DESCANSO", "हाफटाइम की प्रतीक्षा", "하프타임 대기"],
    "1H spread push": ["1H spread push", "上半场让分走盘", "Push del spread de 1.ª mitad", "पहले हाफ स्प्रेड पुश", "전반 스프레드 푸시"],
    "chờ 1H/2H spread": ["waiting for exact 1H/2H spread", "等待真实上下半场让分", "esperando el spread exacto de 1.ª/2.ª mitad", "सटीक 1H/2H स्प्रेड की प्रतीक्षा", "정확한 전·후반 스프레드 대기"],
    "chờ 1H odds": ["waiting for 1H odds", "等待上半场赔率", "esperando cuotas de 1.ª mitad", "1H ऑड्स की प्रतीक्षा", "전반 배당 대기"],
    "Không có line 2H thật": ["No real 2H line", "没有真实下半场盘口", "No hay línea 2H real", "असली 2H लाइन नहीं", "실제 후반 라인 없음"],
    "Không có kèo đề xuất đã khóa": ["No locked recommendation", "没有已锁定的推荐投注", "No hay recomendación bloqueada", "कोई लॉक किया गया सुझाव नहीं", "고정된 추천 없음"],
    "Chưa có tín hiệu 2H": ["No 2H signal yet", "暂无下半场信号", "Aún no hay señal 2H", "अभी 2H संकेत नहीं", "아직 후반 신호 없음"],
    "Kèo đề xuất": ["Recommended bets", "推荐投注", "Apuestas recomendadas", "सुझाए गए बेट", "추천 베팅"],
    "Chưa có kèo đề xuất hôm nay.": ["No recommended bets today.", "今天没有推荐投注。", "No hay apuestas recomendadas hoy.", "आज कोई सुझाया गया बेट नहीं है।", "오늘 추천 베팅이 없습니다."],
    "Chưa có kèo đề xuất phù hợp bộ lọc.": ["No recommended bets match these filters.", "没有符合筛选条件的推荐投注。", "No hay apuestas recomendadas que coincidan con estos filtros.", "इन फ़िल्टर से मेल खाने वाला कोई सुझाया गया बेट नहीं है।", "필터에 맞는 추천 베팅이 없습니다."],
    "Hành động": ["Action", "操作", "Acción", "कार्रवाई", "작업"],
    "Đề xuất · {stake}u": ["Recommended · {stake}u", "推荐 · {stake}u", "Recomendada · {stake}u", "सुझाया गया · {stake}u", "추천 · {stake}u"],
    "Theo dõi nghiên cứu": ["Research tracking", "研究跟踪", "Seguimiento de estudio", "शोध ट्रैकिंग", "연구 추적"],
    "2H điểm": ["2H score", "下半场比分", "Marcador 2H", "2H स्कोर", "후반 점수"],
    "Cuối ngày": ["End of day", "当日总结", "Fin del día", "दिन का अंत", "일일 마감"],
    "Cộng dồn": ["Cumulative", "累计", "Acumulado", "संचयी", "누적"],
    "Theo ngày": ["By day", "按天", "Por día", "दिन के अनुसार", "일별"],
    "Chi tiết": ["Details", "详情", "Detalles", "विवरण", "상세"],
    "Biểu đồ cả mùa — NFL + NCAAF": ["Full-season chart — NFL + NCAAF", "完整赛季图表 — NFL + NCAAF", "Gráfico de toda la temporada — NFL + NCAAF", "पूरे सीज़न का चार्ट — NFL + NCAAF", "전체 시즌 차트 — NFL + NCAAF"],
    "Tất cả từ tuần 1": ["All since Week 1", "第 1 周以来全部", "Todo desde la semana 1", "सप्ताह 1 से सभी", "1주 차부터 전체"],
    "Kèo mỗi trang biểu đồ": ["Picks per chart page", "每页图表投注数", "Jugadas por página del gráfico", "प्रति चार्ट पेज पिक्स", "차트 페이지당 픽"],
    "Đám đông có đáng theo không?": ["Is the crowd worth following?", "多数意见值得跟随吗？", "¿Vale la pena seguir a la mayoría?", "क्या बहुमत को फ़ॉलो करना सही है?", "다수를 따를 가치가 있나요?"],
    "Xem số liệu chi tiết": ["View detailed statistics", "查看详细统计", "Ver estadísticas detalladas", "विस्तृत आँकड़े देखें", "상세 통계 보기"],
    "Hòa vốn ở khoảng 52,4%. ROI dương nghĩa là có lời nếu mỗi kèo đặt 1 unit ở odds chuẩn.": ["Break-even is about 52.4%. Positive ROI means a profit when staking 1 unit per pick at standard odds.", "盈亏平衡点约为 52.4%。正 ROI 表示按标准赔率每注 1 单位可盈利。", "El punto de equilibrio es aproximadamente 52,4 %. Un ROI positivo indica beneficio apostando 1 unidad por jugada a cuotas estándar.", "ब्रेक-ईवन लगभग 52.4% है। सकारात्मक ROI का अर्थ है मानक ऑड्स पर हर पिक में 1 यूनिट लगाने से लाभ।", "손익분기점은 약 52.4%입니다. 양의 ROI는 표준 배당에서 픽당 1유닛 베팅 시 수익이라는 뜻입니다."],
    "Phong độ expert có giúp pick kế tiếp thắng không?": ["Does expert form help the next pick win?", "专家状态能提高下一注胜率吗？", "¿La forma del experto ayuda a ganar la siguiente jugada?", "क्या विशेषज्ञ का फ़ॉर्म अगला पिक जिताता है?", "전문가 흐름이 다음 픽 승리에 도움이 되나요?"],
    "So sánh các pick trước đây có cùng trạng thái. Mốc cần vượt là 52,4% để hòa vốn.": ["Compares past picks with the same status. The break-even threshold is 52.4%.", "比较相同状态下的历史投注。盈亏平衡门槛为 52.4%。", "Compara jugadas anteriores con el mismo estado. El umbral de equilibrio es 52,4 %.", "समान स्थिति वाले पुराने पिक्स की तुलना करता है। ब्रेक-ईवन सीमा 52.4% है।", "같은 상태의 과거 픽을 비교합니다. 손익분기 기준은 52.4%입니다."],
    "Xem biểu đồ và số liệu chi tiết": ["View chart and detailed statistics", "查看图表及详细统计", "Ver gráfico y estadísticas detalladas", "चार्ट और विस्तृत आँकड़े देखें", "차트 및 상세 통계 보기"],
    "Phong độ theo khoảng thời gian": ["Form by time period", "按时间段的状态", "Forma por periodo", "समय अवधि के अनुसार फ़ॉर्म", "기간별 흐름"],
    "Thói quen chọn side": ["Side-selection tendencies", "选边倾向", "Tendencias al elegir lado", "साइड चुनने की आदत", "사이드 선택 성향"],
    "Trend Radar — 7 ngày gần nhất": ["Trend Radar — last 7 days", "趋势雷达 — 最近 7 天", "Radar de tendencias — últimos 7 días", "ट्रेंड रडार — पिछले 7 दिन", "트렌드 레이더 — 최근 7일"],
    "Tỷ lệ picks": ["Pick consensus", "投注共识比例", "Consenso de jugadas", "पिक सहमति", "픽 동의율"],
    "Kết quả “Cách của bạn” theo đúng tỷ lệ expert, tách Mon–Fri và Sat–Sun.": ["Results for “Your method” by exact expert-consensus rate, split into Mon–Fri and Sat–Sun.", "“你的策略”结果按准确专家共识比例统计，并分为周一至周五与周六至周日。", "Resultados de “Tu método” según el porcentaje exacto de expertos, separados entre lun.–vie. y sáb.–dom.", "सटीक विशेषज्ञ सहमति दर के अनुसार “आपकी रणनीति” के नतीजे, सोम–शुक्र और शनि–रवि में अलग।", "정확한 전문가 동의율에 따른 ‘내 전략’ 결과를 월–금과 토–일로 나눕니다."],
    "Units & drawdown": ["Units & drawdown", "单位与回撤", "Unidades y caída máxima", "यूनिट और ड्रॉडाउन", "유닛 및 낙폭"],
    "Drawdown": ["Drawdown", "回撤", "Caída máxima", "ड्रॉडाउन", "낙폭"],
    "Chấm tại line âm đầu tiên S21 thấy; closing line chỉ dùng đo CLV.": ["Graded at the first negative line seen by S21; the closing line is used only to measure CLV.", "按 S21 首次记录的负让分结算；收盘盘口仅用于衡量 CLV。", "Se califica con la primera línea negativa vista por S21; la línea de cierre solo mide el CLV.", "S21 की पहली देखी गई नेगेटिव लाइन पर ग्रेड; क्लोज़िंग लाइन केवल CLV मापने के लिए है।", "S21이 처음 확인한 마이너스 라인으로 채점하며, 클로징 라인은 CLV 측정에만 사용합니다."],
    "Win% theo tuần (tất cả giải)": ["Weekly win rate (all leagues)", "每周胜率（所有联赛）", "Porcentaje de victoria semanal (todas las ligas)", "साप्ताहिक जीत दर (सभी लीग)", "주간 승률(전체 리그)"],
    "Số liệu theo tuần": ["Weekly statistics", "每周统计", "Estadísticas semanales", "साप्ताहिक आँकड़े", "주간 통계"],
    "Lịch sử mùa — consensus theo số picks trên thẻ By Game": ["Season history — consensus by pick count on the By Game card", "赛季历史 — 按 By Game 卡片的投注数统计共识", "Historial de temporada — consenso por número de selecciones en la tarjeta By Game", "सीज़न इतिहास — By Game कार्ड पर पिक संख्या के अनुसार सहमति", "시즌 기록 — By Game 카드의 픽 수별 컨센서스"],
    "Danh sách kèo": ["Pick list", "投注列表", "Lista de jugadas", "पिक सूची", "픽 목록"],
    "Sắp xếp": ["Sort", "排序", "Ordenar", "क्रमबद्ध करें", "정렬"],
    "Cập nhật lần cuối": ["Last updated", "最后更新", "Última actualización", "अंतिम अपडेट", "마지막 업데이트"],
    "Xem chi tiết": ["View details", "查看详情", "Ver detalles", "विवरण देखें", "상세 보기"],
    "Ẩn chi tiết": ["Hide details", "隐藏详情", "Ocultar detalles", "विवरण छिपाएँ", "상세 숨기기"],
    "Chờ thêm": ["Wait for more data", "等待更多数据", "Esperar más datos", "और डेटा की प्रतीक्षा", "추가 데이터 대기"],
    "Không pick": ["No pick", "不投注", "Sin jugada", "कोई पिक नहीं", "픽 없음"],
    "Chưa bắt đầu": ["Not started", "未开始", "No iniciado", "शुरू नहीं हुआ", "시작 전"],
    "Đã kết thúc": ["Final", "已结束", "Finalizado", "समाप्त", "종료"],
    "Tạm hoãn": ["Postponed", "延期", "Aplazado", "स्थगित", "연기"],
    "Đã hủy": ["Canceled", "已取消", "Cancelado", "रद्द", "취소"],
    "Line mở": ["Opening line", "开盘盘口", "Línea de apertura", "ओपनिंग लाइन", "오프닝 라인"],
    "Line hiện tại": ["Current line", "当前盘口", "Línea actual", "मौजूदा लाइन", "현재 라인"],
    "Closing line": ["Closing line", "收盘盘口", "Línea de cierre", "क्लोज़िंग लाइन", "클로징 라인"],
    "Nguồn line": ["Line source", "盘口来源", "Fuente de la línea", "लाइन स्रोत", "라인 출처"],
    "Số picks": ["Pick count", "投注数", "Número de jugadas", "पिक संख्या", "픽 수"],
    "Tỷ lệ expert": ["Expert consensus", "专家共识比例", "Consenso de expertos", "विशेषज्ञ सहमति", "전문가 동의율"],
    "Bên đông": ["Majority side", "多数方", "Lado mayoritario", "बहुमत की साइड", "다수 쪽"],
    "Consensus ≥60%": ["Consensus ≥60%", "共识 ≥60%", "Consenso ≥60%", "सहमति ≥60%", "컨센서스 ≥60%"],
    "Top 10 expert": ["Top 10 experts", "前 10 位专家", "10 mejores expertos", "शीर्ष 10 विशेषज्ञ", "상위 10 전문가"],
    "Win% cộng dồn": ["Cumulative win rate", "累计胜率", "Porcentaje de victoria acumulado", "संचयी जीत दर", "누적 승률"],
    "Push": ["Push", "走盘", "Nula", "पुश", "푸시"],
    "Xem game nào được chọn và nên đặt bên nào.": ["See which games were selected and which side to bet.", "查看哪些比赛入选以及应投注哪一方。", "Consulta qué partidos fueron seleccionados y qué lado apostar.", "देखें कौन से मैच चुने गए हैं और किस साइड पर बेट करना है।", "선택된 경기와 베팅할 쪽을 확인하세요."],
    "Ưu tiên ô Quyết định. Mở từng game để xem tín hiệu hỗ trợ; mục Bỏ qua không phải kèo đề xuất.": ["Start with the Decision box. Open each game for supporting signals; Skip items are not recommended picks.", "优先查看“决策”框。打开每场比赛可查看支持信号；“跳过”项目并非推荐投注。", "Empieza por el cuadro Decisión. Abre cada partido para ver señales de apoyo; Omitir no es una jugada recomendada.", "पहले निर्णय बॉक्स देखें। सहायक संकेतों के लिए हर मैच खोलें; छोड़ें वाले आइटम सुझाए गए पिक्स नहीं हैं।", "결정 상자를 먼저 보세요. 각 경기를 열어 보조 신호를 확인할 수 있으며, 건너뛰기 항목은 추천 픽이 아닙니다."],
    "Chỉ đưa lựa chọn khi có điểm 1H và line 2H thật.": ["A pick is shown only when a first-half score and a real second-half line are available.", "仅在有上半场比分和真实下半场盘口时显示投注。", "Solo se muestra una jugada cuando hay marcador de la primera mitad y una línea real de la segunda.", "पिक तभी दिखता है जब पहले हाफ का स्कोर और असली दूसरे हाफ की लाइन उपलब्ध हो।", "전반 점수와 실제 후반 라인이 있을 때만 픽을 표시합니다."],
    "Spread chọn phía ngược với đội thua ATS hiệp một; Total chọn ngược kết quả Over/Under hiệp một.": ["For spreads, take the opposite side of the team that lost first-half ATS; for totals, fade the first-half Over/Under result.", "让分盘选择上半场 ATS 输盘球队的对手；大小分则反向选择上半场结果。", "En spread, elige el lado opuesto al equipo que perdió ATS en la primera mitad; en totales, contradice el resultado Over/Under de la primera.", "स्प्रेड में पहले हाफ ATS हारने वाली टीम के विपरीत साइड लें; टोटल में पहले हाफ के Over/Under नतीजे के विपरीत जाएँ।", "스프레드는 전반 ATS 패배 팀의 반대편을, 토탈은 전반 오버/언더 결과의 반대를 선택합니다."],
    "Theo dõi các cách đánh đã được ghi trước giờ đá.": ["Track strategies recorded before kickoff.", "跟踪开赛前记录的策略。", "Sigue las estrategias registradas antes del inicio.", "खेल शुरू होने से पहले दर्ज रणनीतियों को ट्रैक करें।", "경기 전에 기록된 전략을 추적합니다."],
    "Xanh/đỏ là kết quả live. Chưa đủ mẫu vẫn chỉ dùng để nghiên cứu, không coi là bảo đảm.": ["Green/red reflects live results. A small sample is for research only and is not a guarantee.", "绿色/红色表示实时结果。样本不足时仅供研究，不代表保证。", "Verde/rojo refleja resultados en vivo. Una muestra pequeña es solo para investigación y no garantiza nada.", "हरा/लाल लाइव नतीजे दर्शाता है। छोटा नमूना केवल शोध के लिए है, कोई गारंटी नहीं।", "초록/빨강은 실시간 결과입니다. 표본이 부족하면 연구용일 뿐 보장이 아닙니다."],
    "Kiểm tra cách đánh gần đây thắng hay thua.": ["Check whether the strategy has won or lost recently.", "查看该策略近期的胜负情况。", "Comprueba si la estrategia ganó o perdió recientemente.", "देखें रणनीति ने हाल में जीत हासिल की या हार।", "최근 전략의 승패를 확인합니다."],
    "Mon–Fri tính theo bên đông; Sat–Sun tính đánh ngược. Bộ lọc phía trên áp dụng cho toàn trang.": ["Mon–Fri follows the majority; Sat–Sun fades it. The filters above apply to the whole page.", "周一至周五跟随多数；周六至周日反向多数。上方筛选适用于整页。", "Lun.–vie. sigue a la mayoría; sáb.–dom. va en contra. Los filtros superiores se aplican a toda la página.", "सोम–शुक्र बहुमत को फ़ॉलो और शनि–रवि उसके विपरीत चलते हैं। ऊपर के फ़िल्टर पूरे पेज पर लागू होते हैं।", "월–금은 다수를 따르고 토–일은 반대로 갑니다. 위 필터는 전체 페이지에 적용됩니다."],
    "Xem vị trí hiện tại và khả năng vào playoff.": ["View current position and playoff probability.", "查看当前排名和进入季后赛的概率。", "Consulta la posición actual y la probabilidad de playoffs.", "मौजूदा स्थान और प्लेऑफ़ संभावना देखें।", "현재 순위와 플레이오프 진출 확률을 확인합니다."],
    "Seed là vị trí hiện tại; phần trăm là dự báo cuối mùa. NBA nằm cuối cho tới khi postseason bắt đầu.": ["Seed is the current position; the percentage is the end-of-season forecast. NBA stays last until the postseason begins.", "种子位是当前排名；百分比为赛季末预测。NBA 在季后赛开始前排在页面末尾。", "El seed es la posición actual; el porcentaje es el pronóstico de fin de temporada. La NBA queda al final hasta que empiece la postemporada.", "सीड मौजूदा स्थान है; प्रतिशत सीज़न-अंत पूर्वानुमान है। पोस्टसीज़न शुरू होने तक NBA अंत में रहता है।", "시드는 현재 순위이고 퍼센트는 시즌 종료 예측입니다. NBA는 포스트시즌 시작 전까지 맨 아래에 표시됩니다."],
    "Xem người dùng, nội dung được mở nhiều và tình trạng site.": ["View visitors, most-opened content, and site health.", "查看访客、最常打开的内容及网站状态。", "Consulta visitantes, contenido más abierto y estado del sitio.", "विज़िटर, सबसे अधिक खोला गया कंटेंट और साइट की स्थिति देखें।", "방문자, 많이 본 콘텐츠, 사이트 상태를 확인합니다."],
    "Unique không đếm lặp cùng trình duyệt trong ngày. City chỉ là vị trí gần đúng và không hiển thị IP.": ["Unique does not recount the same browser within a day. City is approximate and IP addresses are not displayed.", "Unique 不会在同一天重复计算同一浏览器。城市仅为大致位置，且不显示 IP。", "Unique no vuelve a contar el mismo navegador durante el día. La ciudad es aproximada y no se muestra la IP.", "Unique एक दिन में उसी ब्राउज़र को दोबारा नहीं गिनता। शहर अनुमानित है और IP नहीं दिखाया जाता।", "Unique는 같은 날 동일 브라우저를 중복 집계하지 않습니다. 도시는 대략적 위치이며 IP는 표시하지 않습니다."],
    "Xem line, biến động giá và kết quả MLS, LaLiga, Premier League.": ["View lines, price movement, and MLS, LaLiga, and Premier League results.", "查看 MLS、LaLiga 和英超的盘口、赔率变化及结果。", "Consulta líneas, movimientos de precio y resultados de MLS, LaLiga y Premier League.", "MLS, LaLiga और Premier League की लाइन, भाव बदलाव और नतीजे देखें।", "MLS, 라리가, 프리미어리그의 라인, 가격 변동, 결과를 확인합니다."],
    "Hạng #1 là game có biến động thị trường mạnh nhất; đây là tín hiệu line, chưa phải lệnh đặt tự động.": ["Rank #1 is the game with the strongest market movement; this is a line signal, not an automatic bet.", "排名第 1 的比赛市场波动最强；这是盘口信号，并非自动下注指令。", "El puesto #1 es el partido con mayor movimiento de mercado; es una señal de línea, no una apuesta automática.", "रैंक #1 वाला मैच सबसे मजबूत मार्केट मूवमेंट वाला है; यह लाइन संकेत है, ऑटोमेटिक बेट नहीं।", "1위는 시장 변동이 가장 큰 경기입니다. 라인 신호일 뿐 자동 베팅 지시가 아닙니다."],
    "Nhìn toàn bộ kèo theo tuần bằng màu thắng và thua.": ["View all picks by week, colored by wins and losses.", "按周查看全部投注，并以颜色区分胜负。", "Consulta todas las jugadas por semana, con colores para ganadas y perdidas.", "सभी पिक्स को सप्ताह के अनुसार जीत और हार के रंगों में देखें।", "모든 픽을 주별로 보고 승패 색상으로 구분합니다."],
    "Chấm màu thể hiện kết quả; vị trí ngang là tỷ lệ expert cùng phía. Dùng bộ chọn tuần để thu hẹp.": ["Dot color shows the result; horizontal position shows the share of experts on the same side. Use the week selector to narrow the view.", "圆点颜色表示结果；横向位置表示同侧专家比例。使用周选择器缩小范围。", "El color del punto muestra el resultado; la posición horizontal, el porcentaje de expertos del mismo lado. Usa el selector de semana para acotar.", "बिंदु का रंग नतीजा और क्षैतिज स्थान उसी साइड के विशेषज्ञों का अनुपात दिखाता है। सप्ताह चयन से दायरा घटाएँ।", "점 색상은 결과, 가로 위치는 같은 쪽 전문가 비율입니다. 주 선택기로 범위를 좁히세요."],
    "Kiểm tra lúc nào nên theo hoặc đánh ngược số đông expert.": ["Check when to follow or fade the expert majority.", "查看何时应跟随或反向专家多数意见。", "Comprueba cuándo seguir o contradecir a la mayoría de expertos.", "देखें विशेषज्ञ बहुमत को कब फ़ॉलो या फ़ेड करना चाहिए।", "전문가 다수를 언제 따르거나 반대로 갈지 확인합니다."],
    "Theo nhãn xanh ở từng nhóm tỷ lệ. Chờ thêm nghĩa là số mẫu còn ít; Tránh nghĩa là cả hai phía chưa có lời.": ["Follow the green label in each consensus band. Wait for more means the sample is small; Avoid means neither side is profitable yet.", "按各共识区间的绿色标签操作。“等待更多”表示样本较小；“避开”表示双方目前都未盈利。", "Sigue la etiqueta verde de cada rango. Esperar más indica una muestra pequeña; Evitar significa que ningún lado es rentable aún.", "हर सहमति समूह में हरे लेबल को फ़ॉलो करें। और डेटा की प्रतीक्षा का अर्थ छोटा नमूना है; बचें का अर्थ है कि अभी कोई साइड लाभ में नहीं।", "각 동의율 구간의 초록 라벨을 따르세요. 추가 대기는 표본 부족, 피하기는 양쪽 모두 아직 수익이 없다는 뜻입니다."],
    "Xem phong độ expert có lặp lại ở pick kế tiếp hay không.": ["See whether an expert's form carries into the next pick.", "查看专家状态是否会延续到下一注。", "Comprueba si la forma del experto se repite en la siguiente jugada.", "देखें विशेषज्ञ का फ़ॉर्म अगले पिक में दोहरता है या नहीं।", "전문가 흐름이 다음 픽에도 이어지는지 확인합니다."],
    "Ưu tiên nhóm đủ mẫu và vượt 52,4%. Nhấn một expert để xem riêng lịch sử và thói quen chọn side.": ["Prioritize groups with enough data and a rate above 52.4%. Select an expert to view individual history and side tendencies.", "优先查看样本充足且高于 52.4% 的组。点击专家可查看其个人历史和选边倾向。", "Prioriza grupos con muestra suficiente y más de 52,4 %. Pulsa un experto para ver su historial y tendencias de lado.", "पर्याप्त नमूने और 52.4% से ऊपर वाले समूह को प्राथमिकता दें। विशेषज्ञ चुनकर उसका इतिहास और साइड आदतें देखें।", "표본이 충분하고 52.4%를 넘는 그룹을 우선하세요. 전문가를 눌러 개인 기록과 사이드 성향을 확인합니다."],
    "Tìm tín hiệu đang tốt lên hoặc xấu đi trong bảy ngày gần nhất.": ["Find signals that improved or weakened over the last seven days.", "查找最近 7 天变强或变弱的信号。", "Encuentra señales que mejoraron o empeoraron en los últimos siete días.", "पिछले सात दिनों में मजबूत या कमजोर हुए संकेत खोजें।", "최근 7일 동안 좋아지거나 나빠진 신호를 찾습니다."],
    "ROI dương là có lời; drawdown là mức giảm từ đỉnh. Radar dùng để phát hiện thay đổi, không tự chọn kèo.": ["Positive ROI means profit; drawdown is the decline from a peak. Radar detects changes and does not choose picks automatically.", "正 ROI 表示盈利；回撤是从峰值的下跌幅度。雷达用于发现变化，不会自动选注。", "Un ROI positivo indica beneficio; el drawdown es la caída desde un máximo. El radar detecta cambios, no elige jugadas automáticamente.", "सकारात्मक ROI लाभ है; ड्रॉडाउन शिखर से गिरावट है। रडार बदलाव पहचानता है, खुद पिक नहीं चुनता।", "양의 ROI는 수익, 낙폭은 고점 대비 하락입니다. 레이더는 변화를 찾을 뿐 자동으로 픽하지 않습니다."],
    "So sánh tỷ lệ expert và kết quả từ đầu mùa.": ["Compare expert consensus and results since the start of the season.", "比较赛季开始以来的专家共识与结果。", "Compara el consenso de expertos y los resultados desde el inicio de la temporada.", "सीज़न की शुरुआत से विशेषज्ञ सहमति और नतीजों की तुलना करें।", "시즌 시작 이후 전문가 동의율과 결과를 비교합니다."],
    "Theo = cùng side đa số; Ngược = phía còn lại. Chọn tuần ở bảng cuối để xem từng game.": ["Follow = majority side; Fade = the other side. Select a week in the final table to view each game.", "跟随 = 多数方；反向 = 另一方。在最后一张表选择周次可查看每场比赛。", "Seguir = lado mayoritario; En contra = lado opuesto. Selecciona una semana en la tabla final para ver cada partido.", "फ़ॉलो = बहुमत की साइड; फ़ेड = दूसरी साइड। हर मैच देखने के लिए अंतिम तालिका में सप्ताह चुनें।", "따르기 = 다수 쪽, 반대 = 반대편입니다. 마지막 표에서 주를 선택해 각 경기를 확인합니다."],
    "Tách riêng game NBA được nhiều expert chú ý.": ["Separates NBA games receiving the most expert attention.", "单独列出最受专家关注的 NBA 比赛。", "Separa los partidos NBA que más atención reciben de los expertos.", "सबसे अधिक विशेषज्ञ ध्यान वाले NBA मैच अलग दिखाता है।", "전문가 관심이 많은 NBA 경기를 따로 표시합니다."],
    "Bảng đầu chỉ giữ game có ít nhất 7 picks. Bảng cuối vẫn liệt kê tất cả game có picks để đối chiếu.": ["The first table keeps only games with at least 7 picks. The last table lists every game with picks for comparison.", "第一张表仅保留至少 7 个投注的比赛。最后一张表仍列出所有有投注的比赛供比较。", "La primera tabla solo conserva partidos con al menos 7 selecciones. La última muestra todos los partidos con jugadas para comparar.", "पहली तालिका में केवल कम से कम 7 पिक्स वाले मैच हैं। तुलना के लिए अंतिम तालिका सभी पिक्स वाले मैच दिखाती है।", "첫 표는 픽이 7개 이상인 경기만, 마지막 표는 비교용으로 픽이 있는 모든 경기를 표시합니다."],
    "Đánh giá cách Mon–Fri theo đông, Sat–Sun đánh ngược từ tuần 1.": ["Evaluate the method of following the majority Mon–Fri and fading it Sat–Sun since Week 1.", "评估从第 1 周起周一至周五跟随多数、周六至周日反向多数的方法。", "Evalúa desde la semana 1 el método de seguir a la mayoría lun.–vie. y contradecirla sáb.–dom.", "सप्ताह 1 से सोम–शुक्र बहुमत फ़ॉलो और शनि–रवि फ़ेड करने के तरीके का मूल्यांकन करें।", "1주 차부터 월–금 다수 따르기, 토–일 반대 전략을 평가합니다."],
    "Xem KPI trước, sau đó độ nhạy số picks. Bảng từng kèo chỉ dùng khi cần kiểm tra chi tiết.": ["Review KPIs first, then pick-count sensitivity. Use the pick-by-pick table only for detailed checks.", "先查看 KPI，再看投注数敏感度。逐注表仅用于详细核查。", "Revisa primero los KPI y después la sensibilidad al número de selecciones. Usa la tabla jugada por jugada solo para comprobaciones detalladas.", "पहले KPI, फिर पिक संख्या की संवेदनशीलता देखें। हर पिक की तालिका केवल विस्तृत जाँच के लिए उपयोग करें।", "먼저 KPI, 다음으로 픽 수 민감도를 보세요. 픽별 표는 상세 확인이 필요할 때만 사용합니다."],
    "Ước tính khả năng thắng dựa trên các tình huống cũ giống nhau.": ["Estimate win probability from similar historical situations.", "根据相似历史情形估算胜率。", "Estima la probabilidad de ganar a partir de situaciones históricas similares.", "मिलती-जुलती पुरानी स्थितियों से जीत की संभावना का अनुमान लगाएँ।", "유사한 과거 상황으로 승리 확률을 추정합니다."],
    "Chỉ đáng chú ý khi backtest vượt 52,4% và có đủ mẫu. Phần trăm là ước tính, không phải odds sportsbook.": ["It is noteworthy only when the backtest exceeds 52.4% with enough data. The percentage is an estimate, not sportsbook odds.", "仅当回测高于 52.4% 且样本充足时才值得关注。该百分比是估计值，并非博彩公司的赔率。", "Solo es relevante si el backtest supera el 52,4 % con muestra suficiente. El porcentaje es una estimación, no cuotas de la casa.", "यह तभी ध्यान देने योग्य है जब बैकटेस्ट पर्याप्त नमूने के साथ 52.4% से ऊपर हो। प्रतिशत अनुमान है, sportsbook ऑड्स नहीं।", "백테스트가 충분한 표본으로 52.4%를 넘을 때만 주목할 만합니다. 퍼센트는 추정치이며 스포츠북 배당이 아닙니다."],
    "Theo tuần": ["By week", "按周", "Por semana", "सप्ताह के अनुसार", "주별"],
    "NBA — kèo sắp đá có từ 7 picks trở lên": ["NBA — upcoming games with at least 7 picks", "NBA — 至少有 7 个投注的即将开始比赛", "NBA — próximos partidos con al menos 7 selecciones", "NBA — कम से कम 7 पिक्स वाले आगामी मैच", "NBA — 픽 7개 이상인 예정 경기"],
    "NBA — kèo đã chấm có từ 7 picks": ["NBA — graded games with at least 7 picks", "NBA — 至少有 7 个投注的已结算比赛", "NBA — partidos calificados con al menos 7 selecciones", "NBA — कम से कम 7 पिक्स वाले ग्रेडेड मैच", "NBA — 픽 7개 이상인 채점 경기"],
    "NBA — tất cả trận sắp đá có picks": ["NBA — all upcoming games with picks", "NBA — 所有有投注的即将开始比赛", "NBA — todos los próximos partidos con jugadas", "NBA — पिक्स वाले सभी आगामी मैच", "NBA — 픽이 있는 모든 예정 경기"],
    "Cách của bạn áp vào cả mùa — tuần 1 đến nay": ["Your method across the full season — Week 1 to now", "你的策略用于整个赛季 — 从第 1 周至今", "Tu método en toda la temporada — desde la semana 1", "पूरे सीज़न पर आपकी रणनीति — सप्ताह 1 से अब तक", "전체 시즌에 적용한 내 전략 — 1주 차부터 현재"],
    "NFL — Mon–Fri theo đám đông, Sat–Sun đánh ngược": ["NFL — follow the crowd Mon–Fri, fade Sat–Sun", "NFL — 周一至周五跟随多数，周六至周日反向", "NFL — seguir a la mayoría lun.–vie., contradecir sáb.–dom.", "NFL — सोम–शुक्र बहुमत फ़ॉलो, शनि–रवि फ़ेड", "NFL — 월–금 다수 따르기, 토–일 반대"],
    "NCAAF — Mon–Fri theo đám đông, Sat–Sun đánh ngược": ["NCAAF — follow the crowd Mon–Fri, fade Sat–Sun", "NCAAF — 周一至周五跟随多数，周六至周日反向", "NCAAF — seguir a la mayoría lun.–vie., contradecir sáb.–dom.", "NCAAF — सोम–शुक्र बहुमत फ़ॉलो, शनि–रवि फ़ेड", "NCAAF — 월–금 다수 따르기, 토–일 반대"],
    "Độ nhạy theo số picks": ["Sensitivity by pick count", "按投注数的敏感度", "Sensibilidad por número de selecciones", "पिक संख्या के अनुसार संवेदनशीलता", "픽 수별 민감도"],
    "Từng kèo": ["Pick by pick", "逐注", "Jugada por jugada", "हर पिक", "픽별"],
    "Dự báo theo cách của bạn": ["Forecast using your method", "按你的策略预测", "Pronóstico con tu método", "आपकी रणनीति के अनुसार पूर्वानुमान", "내 전략 기반 예측"],
    "Kèo sắp đá — xác suất thắng ước tính": ["Upcoming picks — estimated win probability", "即将开始的投注 — 预估胜率", "Próximas jugadas — probabilidad estimada de ganar", "आगामी पिक्स — अनुमानित जीत संभावना", "예정 픽 — 예상 승리 확률"],
    "Các tình huống trong quá khứ": ["Historical situations", "历史情形", "Situaciones históricas", "पुरानी स्थितियाँ", "과거 상황"],
    "NFL · Cây playoff dự đoán": ["NFL · Predicted playoff tree", "NFL · 季后赛预测树", "NFL · Árbol previsto de playoffs", "NFL · अनुमानित प्लेऑफ़ ट्री", "NFL · 예상 플레이오프 트리"],
    "NCAAF · Cây CFP dự đoán": ["NCAAF · Predicted CFP tree", "NCAAF · CFP 预测树", "NCAAF · Árbol previsto del CFP", "NCAAF · अनुमानित CFP ट्री", "NCAAF · 예상 CFP 트리"],
    "5.000 MÔ PHỎNG": ["5,000 SIMULATIONS", "5,000 次模拟", "5.000 SIMULACIONES", "5,000 सिमुलेशन", "5,000회 시뮬레이션"],
    "Kết quả mỗi trận làm thay đổi record, point differential và lịch còn lại; S21 chạy lại mô hình rồi tự đổi seed trong cây.": ["Each result changes the record, point differential, and remaining schedule; S21 reruns the model and updates the tree seeds.", "每场结果都会改变战绩、净胜分和剩余赛程；S21 会重新运行模型并更新树中的种子位。", "Cada resultado cambia el récord, diferencial de puntos y calendario restante; S21 vuelve a ejecutar el modelo y actualiza los seeds.", "हर नतीजा रिकॉर्ड, पॉइंट डिफरेंशियल और बाकी शेड्यूल बदलता है; S21 मॉडल फिर चलाकर ट्री के सीड अपडेट करता है।", "각 경기 결과가 기록, 득실차, 남은 일정을 바꾸며 S21이 모델을 다시 실행해 트리 시드를 갱신합니다."],
    "Dựa trên CFP rank, record, point differential và conference leader. Seed 1–4 được nghỉ vòng đầu.": ["Based on CFP rank, record, point differential, and conference leaders. Seeds 1–4 receive a first-round bye.", "基于 CFP 排名、战绩、净胜分和联盟领头羊。1–4 号种子首轮轮空。", "Basado en ranking CFP, récord, diferencial de puntos y líderes de conferencia. Los seeds 1–4 descansan en primera ronda.", "CFP रैंक, रिकॉर्ड, पॉइंट डिफरेंशियल और कॉन्फ़्रेंस लीडर पर आधारित।सीड 1–4 को पहले राउंड में बाय मिलता है।", "CFP 순위, 기록, 득실차, 콘퍼런스 선두를 기반으로 하며 1–4번 시드는 1라운드 부전승입니다."],
    "NFL Playoff Picture": ["NFL Playoff Picture", "NFL 季后赛形势", "Panorama de playoffs de la NFL", "NFL प्लेऑफ़ स्थिति", "NFL 플레이오프 구도"],
    "là vị trí nếu mùa giải kết thúc hôm nay.": ["is the position if the season ended today.", "是赛季今天结束时的排名。", "es la posición si la temporada terminara hoy.", "वह स्थान है जो सीज़न आज खत्म होने पर होगा।", "는 시즌이 오늘 끝날 경우의 순위입니다."],
    "là mô hình 5.000 lần mô phỏng lịch còn lại, có tính record, point differential và độ khó đối thủ; vì vậy đội seed thấp hơn hiện tại vẫn có thể có xác suất cao hơn.": ["uses 5,000 simulations of the remaining schedule with record, point differential, and opponent strength; a currently lower seed can therefore have a higher probability.", "使用 5,000 次剩余赛程模拟，并考虑战绩、净胜分和对手强度；因此当前种子位较低的球队仍可能有更高概率。", "usa 5.000 simulaciones del calendario restante con récord, diferencial de puntos y dificultad de rivales; por eso un seed actual más bajo puede tener mayor probabilidad.", "बाकी शेड्यूल के 5,000 सिमुलेशन में रिकॉर्ड, पॉइंट डिफरेंशियल और विरोधी की ताकत शामिल है; इसलिए अभी कम सीड वाली टीम की संभावना अधिक हो सकती है।", "남은 일정을 기록, 득실차, 상대 난이도로 5,000회 시뮬레이션하므로 현재 낮은 시드 팀의 확률이 더 높을 수도 있습니다."],
    "NCAAF · CFP": ["NCAAF · CFP", "NCAAF · CFP", "NCAAF · CFP", "NCAAF · CFP", "NCAAF · CFP"],
    "CFP Rankings + 5 conference leaders · % là dự đoán của site, không phải ESPN.": ["CFP Rankings + 5 conference leaders · % is the site's forecast, not ESPN's.", "CFP 排名 + 5 个联盟领头羊 · 百分比为本站预测，并非 ESPN 数据。", "Ranking CFP + 5 líderes de conferencia · el % es el pronóstico del sitio, no de ESPN.", "CFP रैंकिंग + 5 कॉन्फ़्रेंस लीडर · % साइट का अनुमान है, ESPN का नहीं।", "CFP 순위 + 5개 콘퍼런스 선두 · %는 ESPN이 아닌 사이트 예측입니다."],
    "Mô hình": ["Model", "模型", "Modelo", "मॉडल", "모델"],
    "Seed 1–6 vào thẳng Playoff · seed 7–10 vào Play-In · ▲/▼ là thay đổi thứ hạng từ lần cập nhật ESPN trước.": ["Seeds 1–6 go directly to the playoffs · seeds 7–10 enter the Play-In · ▲/▼ shows rank change since the previous ESPN update.", "1–6 号种子直接进入季后赛 · 7–10 号进入附加赛 · ▲/▼ 表示自上次 ESPN 更新后的排名变化。", "Seeds 1–6 van directo a playoffs · 7–10 al Play-In · ▲/▼ indica el cambio desde la actualización anterior de ESPN.", "सीड 1–6 सीधे प्लेऑफ़ में · 7–10 Play-In में · ▲/▼ पिछली ESPN अपडेट से रैंक बदलाव दिखाता है।", "1–6번 시드는 플레이오프 직행 · 7–10번은 플레이인 · ▲/▼는 이전 ESPN 업데이트 이후 순위 변동입니다."],
    "Traffic hôm nay": ["Today's traffic", "今日流量", "Tráfico de hoy", "आज का ट्रैफ़िक", "오늘의 트래픽"],
    "Mục xem nhiều": ["Most viewed", "最多浏览", "Más visto", "सबसे अधिक देखा गया", "많이 본 항목"],
    "City gần đúng": ["Approximate city", "大致城市", "Ciudad aproximada", "अनुमानित शहर", "대략적 도시"],
    "Tháng": ["Month", "月", "Mes", "महीना", "월"],
    "Health & cảnh báo": ["Health & alerts", "运行状况与警报", "Estado y alertas", "स्थिति और अलर्ट", "상태 및 경고"],
    "Kèo đa số sắp tới": ["Upcoming majority picks", "即将开始的多数方投注", "Próximas jugadas mayoritarias", "आगामी बहुमत पिक्स", "예정 다수 픽"],
    "Consensus đã chấm (live)": ["Graded consensus (live)", "已结算共识（实时）", "Consenso calificado (en vivo)", "ग्रेडेड सहमति (लाइव)", "채점된 컨센서스(라이브)"],
    "Picks đã thu": ["Picks collected", "已收集投注", "Jugadas recopiladas", "एकत्र किए गए पिक्स", "수집된 픽"],
    "Quy tắc đã xác nhận": ["Confirmed rules", "已确认规则", "Reglas confirmadas", "पुष्टि किए गए नियम", "확인된 규칙"],
    "Chưa có tin xác minh": ["No verified news yet", "暂无已核实消息", "Aún no hay noticias verificadas", "अभी सत्यापित खबर नहीं", "확인된 뉴스 없음"],
    "Có lợi": ["Favorable", "有利", "Favorable", "अनुकूल", "유리"],
    "Bất lợi": ["Unfavorable", "不利", "Desfavorable", "प्रतिकूल", "불리"],
    "Chưa có tín hiệu": ["No signal yet", "暂无信号", "Aún no hay señal", "अभी कोई संकेत नहीं", "아직 신호 없음"],
    "Chưa có dự báo": ["No forecast yet", "暂无预测", "Aún no hay pronóstico", "अभी पूर्वानुमान नहीं", "아직 예측 없음"],
    "Không ảnh hưởng": ["No impact", "无影响", "Sin impacto", "कोई प्रभाव नहीं", "영향 없음"],
    "Chưa có picks spread": ["No spread picks yet", "暂无让分盘投注", "Aún no hay jugadas de spread", "अभी स्प्रेड पिक्स नहीं", "아직 스프레드 픽 없음"],
    "Chưa có picks xác minh": ["No verified picks yet", "暂无已核实投注", "Aún no hay jugadas verificadas", "अभी सत्यापित पिक्स नहीं", "아직 확인된 픽 없음"],
    "Không có comment": ["No comment", "无评论", "Sin comentario", "कोई टिप्पणी नहीं", "코멘트 없음"],
    "Tín hiệu cho bên bạn đặt": ["Signals for your selected side", "你所选一方的信号", "Señales para el lado elegido", "आपकी चुनी साइड के संकेत", "선택한 쪽의 신호"],
    "Tin tức": ["News", "新闻", "Noticias", "खबरें", "뉴스"],
    "Comment của expert": ["Expert comments", "专家评论", "Comentarios de expertos", "विशेषज्ञ टिप्पणियाँ", "전문가 코멘트"],
    "Chuyên gia chọn spread": ["Expert spread picks", "专家让分盘选择", "Selecciones de spread de expertos", "विशेषज्ञ स्प्रेड पिक्स", "전문가 스프레드 픽"],
    "Chuyên gia chọn winner": ["Expert winner picks", "专家胜负选择", "Selecciones de ganador de expertos", "विशेषज्ञ विजेता पिक्स", "전문가 승자 픽"],
    "Thời tiết (giờ đá)": ["Weather (at kickoff)", "天气（开赛时）", "Clima (al inicio)", "मौसम (खेल के समय)", "날씨(경기 시작 시)"],
    "Thông tin trước trận": ["Pregame information", "赛前信息", "Información previa", "प्रीगेम जानकारी", "경기 전 정보"],
    "Theo dõi — chưa đặt tiền": ["Track — no wager", "观察 — 不下注", "Seguir — sin apostar", "निगरानी — कोई बेट नहीं", "관찰 — 베팅 안 함"],
    "Bỏ qua — tín hiệu ngược nhau": ["Skip — conflicting signals", "跳过 — 信号冲突", "Omitir — señales contradictorias", "छोड़ें — परस्पर विरोधी संकेत", "건너뛰기 — 신호 충돌"],
    "Các kèo": ["Picks", "投注", "Jugadas", "पिक्स", "픽"],
    "Hiện tại": ["Current", "当前", "Actual", "मौजूदा", "현재"],
    "Đang hòa": ["Tied", "平局", "Empatado", "बराबरी", "동점"],
    "Chưa tính": ["Not graded", "未结算", "Sin calificar", "ग्रेड नहीं हुआ", "미채점"],
    "Chưa có box score.": ["No box score yet.", "暂无技术统计。", "Aún no hay box score.", "अभी बॉक्स स्कोर नहीं है।", "아직 박스 스코어가 없습니다."],
    "Side đa số": ["Majority side", "多数方", "Lado mayoritario", "बहुमत की साइड", "다수 쪽"],
    "Lịch sử (live)": ["History (live)", "历史（实时）", "Historial (en vivo)", "इतिहास (लाइव)", "기록(라이브)"],
    "Lịch sử mùa": ["Season history", "赛季历史", "Historial de temporada", "सीज़न इतिहास", "시즌 기록"],
    "Prime games sắp tới": ["Upcoming prime games", "即将开始的焦点比赛", "Próximos partidos estelares", "आगामी प्राइम गेम", "예정 프라임 경기"],
    "Mẫu lịch sử cùng tỷ lệ": ["Historical sample at the same rate", "相同比例的历史样本", "Muestra histórica con el mismo porcentaje", "समान दर का ऐतिहासिक नमूना", "동일 비율 과거 표본"],
    "Giờ ET": ["ET time", "美东时间", "Hora ET", "ET समय", "미 동부 시간"],
    "Chưa có mẫu": ["No sample yet", "暂无样本", "Aún no hay muestra", "अभी नमूना नहीं", "아직 표본 없음"],
    "Chia đều": ["Even split", "均分", "Dividido por igual", "बराबर बँटा", "반반"],
    "Nghiêng nhẹ": ["Slight lean", "轻微倾向", "Ligera inclinación", "हल्का झुकाव", "약한 우세"],
    "Đồng thuận rõ": ["Clear consensus", "明显共识", "Consenso claro", "स्पष्ट सहमति", "뚜렷한 컨센서스"],
    "Gần như tuyệt đối": ["Near unanimous", "近乎一致", "Casi unánime", "लगभग सर्वसम्मति", "거의 만장일치"],
    "CHỜ THÊM": ["WAIT FOR MORE", "等待更多数据", "ESPERAR MÁS", "और प्रतीक्षा", "추가 대기"],
    "THEO BÊN ĐÔNG": ["FOLLOW THE MAJORITY", "跟随多数", "SEGUIR A LA MAYORÍA", "बहुमत को फ़ॉलो", "다수 따르기"],
    "ĐÁNH NGƯỢC": ["FADE THE MAJORITY", "反向多数", "IR CONTRA LA MAYORÍA", "बहुमत के विरुद्ध", "다수 반대"],
    "Phong độ lúc pick": ["Form at pick time", "投注时状态", "Forma al elegir", "पिक के समय फ़ॉर्म", "픽 당시 흐름"],
    "Tất cả ngày": ["All days", "所有日期", "Todos los días", "सभी दिन", "전체 요일"],
    "Khoảng": ["Range", "区间", "Rango", "सीमा", "구간"],
    "Nhóm": ["Group", "组别", "Grupo", "समूह", "그룹"],
    "Tỉ lệ chọn": ["Pick rate", "选择比例", "Porcentaje de elección", "पिक दर", "선택 비율"],
    "Cách tính": ["Method", "计算方法", "Método", "गणना विधि", "계산 방식"],
    "Thị trường": ["Market", "市场", "Mercado", "मार्केट", "시장"],
    "Xếp hạng tín hiệu": ["Signal ranking", "信号排名", "Clasificación de señales", "संकेत रैंकिंग", "신호 순위"],
    "Lịch sử line": ["Line history", "盘口历史", "Historial de línea", "लाइन इतिहास", "라인 기록"],
    "Donate for me": ["Support the site", "支持本站", "Apoya el sitio", "साइट का समर्थन करें", "사이트 후원"],
    "Developed by": ["Developed by", "开发者", "Desarrollado por", "द्वारा विकसित", "개발"],
    "Analytics không cookie · chỉ lưu city gần đúng · không lưu IP": ["Cookie-free analytics · approximate city only · no IP stored", "无 Cookie 分析 · 仅保存大致城市 · 不保存 IP", "Analítica sin cookies · solo ciudad aproximada · no se guarda la IP", "कुकी-रहित एनालिटिक्स · केवल अनुमानित शहर · IP संग्रहीत नहीं", "쿠키 없는 분석 · 대략적인 도시만 저장 · IP 저장 안 함"],
  };

  const dictionaries = {};
  for (const locale of LOCALES) dictionaries[locale] = {};
  for (const [source, values] of Object.entries(rows)) {
    dictionaries.vi[source] = source;
    for (let i = 1; i < LOCALES.length; i += 1) dictionaries[LOCALES[i]][source] = values[i - 1];
  }
  for (const locale of LOCALES) Object.freeze(dictionaries[locale]);
  Object.freeze(dictionaries);
  const sourcePhrases = Object.keys(rows).filter((value) => !value.includes("{")).sort((a, b) => b.length - a.length);
  const sourceByLower = new Map(sourcePhrases.map((value) => [value.toLocaleLowerCase("vi"), value]));
  const templates = Object.keys(rows).filter((value) => value.includes("{")).map((source) => {
    const keys = [];
    const pattern = source.split(/(\{[A-Za-z0-9_]+\})/).map((part) => {
      const match = part.match(/^\{([A-Za-z0-9_]+)\}$/);
      if (match) { keys.push(match[1]); return "(.+?)"; }
      return part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    }).join("");
    return { source, keys, pattern: new RegExp(`^${pattern}$`, "i") };
  });

  const normalize = (value) => {
    const short = String(value || "").trim().toLowerCase().split(/[-_]/)[0];
    return LOCALES.includes(short) ? short : null;
  };
  const storage = () => { try { return root.localStorage || null; } catch (_) { return null; } };
  let current = (() => {
    try { return normalize(storage() && storage().getItem(STORAGE_KEY)) || "vi"; } catch (_) { return "vi"; }
  })();

  const interpolate = (value, vars) => String(value).replace(/\{([A-Za-z0-9_]+)\}/g, (all, key) =>
    vars && Object.prototype.hasOwnProperty.call(vars, key) ? String(vars[key]) : all);
  const preserveCase = (source, translated) => source === source.toLocaleUpperCase("vi") && source !== source.toLocaleLowerCase("vi")
    ? translated.toLocaleUpperCase(TAGS[current]) : translated;
  function text(value, vars) {
    const source = String(value === null || value === undefined ? "" : value);
    if (current === "vi") return interpolate(source, vars);
    const direct = dictionaries[current][source] || dictionaries.vi[source];
    if (direct) return interpolate(direct, vars);
    const caseKey = sourceByLower.get(source.toLocaleLowerCase("vi"));
    if (caseKey) return interpolate(preserveCase(source, dictionaries[current][caseKey] || caseKey), vars);
    for (const template of templates) {
      const match = source.match(template.pattern);
      if (!match) continue;
      const values = Object.fromEntries(template.keys.map((key, index) => [key, match[index + 1]]));
      return interpolate(dictionaries[current][template.source] || template.source, { ...values, ...(vars || {}) });
    }
    // Composite UI labels are common (for example "Ngày · Kết quả"). Replace the longest known phrases
    // first, while leaving team names, odds, expert names and other unknown data untouched.
    let translated = source;
    for (const phrase of sourcePhrases) {
      if (!translated.toLocaleLowerCase("vi").includes(phrase.toLocaleLowerCase("vi"))) continue;
      const escaped = phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      translated = translated.replace(new RegExp(escaped, "gi"), (found) =>
        preserveCase(found, dictionaries[current][phrase] || phrase));
    }
    return interpolate(translated, vars);
  }
  function applyLang() {
    if (root.document && root.document.documentElement) root.document.documentElement.lang = current;
  }
  function setLocale(value) {
    const next = normalize(value);
    if (!next) return false;
    const changed = next !== current; current = next;
    try { if (storage()) storage().setItem(STORAGE_KEY, current); } catch (_) { /* private browsing */ }
    applyLang(); return changed;
  }
  const all = (scope, selector) => {
    if (!scope) return [];
    const result = typeof scope.querySelectorAll === "function" ? Array.from(scope.querySelectorAll(selector)) : [];
    if (typeof scope.matches === "function" && scope.matches(selector)) result.unshift(scope);
    return result;
  };
  function translateDOM(scope) {
    const target = scope || root.document;
    if (!target) return 0;
    let changed = 0;
    for (const node of all(target, "[data-i18n]")) {
      const next = text(node.getAttribute("data-i18n"));
      if (node.textContent !== next) { node.textContent = next; changed += 1; }
    }
    for (const [marker, attr] of [["data-i18n-aria", "aria-label"], ["data-i18n-title", "title"], ["data-i18n-placeholder", "placeholder"]]) {
      for (const node of all(target, `[${marker}]`)) {
        const next = text(node.getAttribute(marker));
        if (node.getAttribute(attr) !== next) { node.setAttribute(attr, next); changed += 1; }
      }
    }
    const doc = target.ownerDocument || (target.nodeType === 9 ? target : root.document);
    if (doc && typeof doc.createTreeWalker === "function") {
      const showText = root.NodeFilter ? root.NodeFilter.SHOW_TEXT : 4;
      const walker = doc.createTreeWalker(target, showText);
      let node;
      while ((node = walker.nextNode())) {
        const parent = node.parentElement;
        if (!parent || (typeof parent.closest === "function" && parent.closest("script,style,noscript,code,pre,[data-i18n-skip]"))) continue;
        const next = text(node.nodeValue);
        if (node.nodeValue !== next) { node.nodeValue = next; changed += 1; }
      }
      for (const node of all(target, "[aria-label],[title],[placeholder],[data-label]")) {
        if (typeof node.closest === "function" && node.closest("[data-i18n-skip]")) continue;
        for (const attr of ["aria-label", "title", "placeholder", "data-label"]) {
          if (!node.hasAttribute || !node.hasAttribute(attr)) continue;
          const before = node.getAttribute(attr), next = text(before);
          if (before !== next) { node.setAttribute(attr, next); changed += 1; }
        }
      }
    }
    applyLang(); return changed;
  }
  function bindSelector(selectOrId) {
    const doc = root.document;
    const select = typeof selectOrId === "string" && doc
      ? (doc.getElementById(selectOrId) || doc.querySelector(selectOrId)) : selectOrId;
    if (!select) return null;
    if ((!select.options || !select.options.length) && doc && typeof doc.createElement === "function") {
      for (const code of LOCALES) {
        const option = doc.createElement("option"); option.value = code; option.textContent = NAMES[code]; select.append(option);
      }
    }
    select.value = current;
    select.setAttribute("aria-label", text("Ngôn ngữ")); select.setAttribute("title", text("Ngôn ngữ"));
    const change = () => {
      if (!setLocale(select.value)) return;
      if (root.location && typeof root.location.reload === "function") root.location.reload();
    };
    select.addEventListener("change", change);
    return () => select.removeEventListener("change", change);
  }
  function observe(scope) {
    const target = scope || (root.document && root.document.body);
    const Observer = root.MutationObserver;
    if (!target || typeof Observer !== "function") return { disconnect() {} };
    const options = { subtree: true, childList: true, characterData: true, attributes: true,
      attributeFilter: ["data-i18n", "data-i18n-aria", "data-i18n-title", "data-i18n-placeholder",
        "aria-label", "title", "placeholder"] };
    const pending = new Set();
    let scheduled = false, stopped = false;
    const contains = (parent, child) => parent === child
      || !!(parent && child && typeof parent.contains === "function" && parent.contains(child));
    const enqueue = (node) => {
      const next = node && node.nodeType === 3 ? node.parentElement : node;
      if (!next) return;
      for (const current of [...pending]) {
        if (contains(current, next)) return;
        if (contains(next, current)) pending.delete(current);
      }
      pending.add(next);
    };
    const schedule = (callback) => {
      if (typeof root.queueMicrotask === "function") root.queueMicrotask(callback);
      else if (typeof root.setTimeout === "function") root.setTimeout(callback, 0);
      else Promise.resolve().then(callback);
    };
    let observer;
    const flush = () => {
      scheduled = false;
      if (stopped || !pending.size) return;
      const roots = [...pending]; pending.clear();
      // Translating text and accessibility attributes is itself a DOM mutation. Disconnecting here prevents
      // the observer from recursively scheduling another full translation pass (which previously froze EN).
      observer.disconnect();
      try { for (const node of roots) translateDOM(node); }
      finally { if (!stopped) observer.observe(target, options); }
    };
    observer = new Observer((mutations) => {
      if (stopped) return;
      for (const mutation of mutations) {
        if (["attributes", "characterData"].includes(mutation.type)) enqueue(mutation.target);
        if (mutation.type === "childList" && mutation.target) enqueue(mutation.target);
        for (const node of mutation.addedNodes || []) {
          if (!mutation.target) enqueue(node);
        }
      }
      if (pending.size && !scheduled) { scheduled = true; schedule(flush); }
    });
    // Translate the existing page before observing so the initial locale change cannot feed the observer.
    translateDOM(target);
    observer.observe(target, options);
    return {
      disconnect() { stopped = true; pending.clear(); observer.disconnect(); },
      takeRecords() { return typeof observer.takeRecords === "function" ? observer.takeRecords() : []; },
    };
  }

  applyLang();
  return Object.freeze({ STORAGE_KEY, LOCALES, TAGS, NAMES, dictionaries, normalize, text, t: text,
    locale: () => current, localeTag: () => TAGS[current], setLocale, translateDOM, bindSelector, observe });
});
