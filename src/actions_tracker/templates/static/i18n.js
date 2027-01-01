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
    "Trung bình trừ FOX": ["Average excluding FOX", "不含 FOX 的平均值", "Media sin FOX", "FOX के बिना औसत", "FOX 제외 평균"],
    "Tổng hợp trừ FOX Total": ["FOX totals excluded from aggregate", "汇总不含 FOX 总分", "Resumen sin totales de FOX", "कुल में FOX Total शामिल नहीं", "합계에서 FOX 총점 제외"],
    "Đang kiểm tra Over/Under · Không tính vào trung bình": ["Reviewing Over/Under · Excluded from average", "大小分核查中 · 不计入平均值", "Más/menos en revisión · Fuera de la media", "ओवर/अंडर की जाँच जारी · औसत से बाहर", "오버/언더 검토 중 · 평균에서 제외"],
    "Line FOX cuối trước trận · Mô phỏng 1u ở −110": ["Last pregame FOX spread · Simulated 1u at −110", "赛前最后 FOX 让分 · 按 −110 模拟 1u", "Última línea FOX previa · Simulación de 1u a −110", "मैच से पहले की अंतिम FOX लाइन · −110 पर 1u का अनुकरण", "경기 전 마지막 FOX 핸디캡 · −110 기준 1u 모의 계산"],
    "Mới nhất": ["Latest", "最新", "Más reciente", "नवीनतम", "최신"],
    "Lịch sử split theo giờ": ["Hourly split history", "每小时投注占比历史", "Historial de porcentajes por hora", "हर घंटे का स्प्लिट इतिहास", "시간별 비율 이력"],
    "Forecast sát giờ đấu": ["Pregame closing forecast", "开赛前收盘预测", "Pronóstico de cierre previo al partido", "मैच शुरू होने से पहले का पूर्वानुमान", "경기 직전 마감 예측"],
    "Mốc trước giờ đấu": ["Time before kickoff", "距开赛时间", "Tiempo antes del inicio", "मैच शुरू होने से पहले का समय", "경기 시작 전 기준 시점"],
    "Chưa có forecast vượt mốc giữ nguyên.": ["No forecast has beaten the no-change baseline yet.", "预测尚未超过维持现值的基准。", "Aún no hay un pronóstico que supere la referencia sin cambios.", "अभी कोई पूर्वानुमान यथास्थिति के आधार से बेहतर नहीं है।", "현재 값 유지 기준을 능가한 예측이 아직 없습니다."],
    "Xác suất ngụ ý Moneyline": ["Moneyline implied probability", "独赢隐含概率", "Probabilidad implícita de Moneyline", "मनीलाइन की निहित संभावना", "머니라인 내재 확률"],
    "Kiểm chứng {n} trận · sai số {model} / {baseline} khi giữ nguyên": ["Validated on {n} games · error {model} vs {baseline} with no change", "验证 {n} 场 · 误差 {model}，现值基准误差 {baseline}", "Validado en {n} partidos · error {model} frente a {baseline} sin cambios", "{n} मैचों पर जाँच · त्रुटि {model}, यथास्थिति में {baseline}", "{n}경기 검증 · 오차 {model}, 현재 값 유지 시 {baseline}"],

    "Chưa có cầu thủ của hai đội trong top 10 ở các chỉ số đã quét.": ["Neither team has a top-10 player in the stats checked.", "在已查的统计项目中，两队均无球员进入前十。", "Ningún jugador de estos equipos está entre los diez primeros en las estadísticas consultadas.", "जाँचे गए आँकड़ों में दोनों टीमों का कोई खिलाड़ी शीर्ष 10 में नहीं है।", "조회한 지표에서 두 팀 모두 상위 10위에 든 선수가 없습니다."],
    "Lịch thi đấu": ["Game schedule", "赛程", "Calendario de partidos", "मैच कार्यक्रम", "경기 일정"],
    "Top 10 cùng phía public": ["Top 10 with the public", "前十球员优势方与大众同向", "Top 10 a favor del público", "टॉप 10 जनता के साथ", "톱 10과 대중의 선택 일치"],
    "Top 10 ngược phía public": ["Top 10 against the public", "前十球员优势方与大众反向", "Top 10 contra el público", "टॉप 10 जनता के खिलाफ़", "톱 10과 대중의 선택 반대"],
    "Chưa có trận trong lịch ngày này.": ["No games on the schedule for this date.", "这一天暂无比赛。", "No hay partidos programados para esta fecha.", "इस तारीख के लिए कोई मैच निर्धारित नहीं है।", "이 날짜에 예정된 경기가 없습니다."],
    "Chờ cập nhật tỷ số": ["Awaiting score update", "等待比分更新", "Pendiente de actualización del marcador", "स्कोर अपडेट की प्रतीक्षा है", "점수 업데이트 대기 중"],
    "Bắt đầu muộn": ["Delayed", "推迟开赛", "Inicio retrasado", "शुरुआत में देरी", "시작 지연"],
    "Tạm dừng": ["Suspended", "暂停", "Suspendido", "स्थगित", "경기 중단"],
    "Kèo đã phát": ["Issued picks", "已发布推荐", "Pronósticos publicados", "जारी किए गए पिक्स", "발행된 픽"],
    "{team} · nghỉ {days} ngày": ["{team} · {days} days of rest", "{team} · 休息 {days} 天", "{team} · {days} días de descanso", "{team} · {days} दिन का आराम", "{team} · 휴식 {days}일"],
    "Thể lực và chấn thương": ["Rest and injuries", "休息与伤病", "Descanso y lesiones", "आराम और चोटें", "휴식 및 부상"],
    "Sân thi đấu": ["Venue", "比赛场馆", "Sede", "मैदान", "경기장"],
    "Line trước trận": ["Pregame lines", "赛前盘口", "Líneas previas al partido", "मैच से पहले की लाइनें", "경기 전 배당선"],
    "Thống kê đội · ESPN": ["Team stats · ESPN", "球队数据 · ESPN", "Estadísticas del equipo · ESPN", "टीम के आँकड़े · ESPN", "팀 통계 · ESPN"],
    "Thành tích": ["Record", "战绩", "Récord", "रिकॉर्ड", "전적"],
    "Thành tích sân khách": ["Away record", "客场战绩", "Récord de visitante", "बाहर खेले मैचों का रिकॉर्ड", "원정 전적"],
    "Thành tích sân nhà": ["Home record", "主场战绩", "Récord de local", "घरेलू मैचों का रिकॉर्ड", "홈 전적"],
    "Xác suất thắng ESPN": ["ESPN win probability", "ESPN 胜率预测", "Probabilidad de victoria de ESPN", "ESPN के अनुसार जीत की संभावना", "ESPN 승리 확률"],
    "Tỷ số": ["Score", "比分", "Marcador", "स्कोर", "점수"],
    "Đối thủ": ["Opponent", "对手", "Rival", "प्रतिद्वंद्वी", "상대 팀"],
    "W = thắng · L = thua · P = hòa kèo": ["W = win · L = loss · P = push", "W = 胜 · L = 负 · P = 走盘", "W = victoria · L = derrota · P = nula", "W = जीत · L = हार · P = पुश", "W = 승 · L = 패 · P = 적중 무효"],
    "5 trận gần nhất": ["Last 5 games", "最近 5 场", "Últimos 5 partidos", "पिछले 5 मैच", "최근 5경기"],
    "Cầu thủ dẫn đầu": ["Team leaders", "队内领先球员", "Líderes del equipo", "टीम के अग्रणी खिलाड़ी", "팀 내 선두 선수"],
    "Chấn thương": ["Injuries", "伤病", "Lesiones", "चोटें", "부상"],
    "Thống kê mỗi trận": ["Per-game stats", "场均数据", "Estadísticas por partido", "प्रति मैच आँकड़े", "경기당 통계"],
    "So sánh hai đội · ESPN": ["Team comparison · ESPN", "两队对比 · ESPN", "Comparación de equipos · ESPN", "टीमों की तुलना · ESPN", "두 팀 비교 · ESPN"],
    "Trung bình mỗi trận mùa này": ["Season averages per game", "本赛季场均数据", "Promedios por partido esta temporada", "इस सीज़न में प्रति मैच औसत", "이번 시즌 경기당 평균"],
    "Tấn công": ["Offense", "进攻", "Ataque", "आक्रमण", "공격"],
    "Phòng thủ": ["Defense", "防守", "Defensa", "रक्षा", "수비"],
    "Phòng thủ & kiểm soát bóng": ["Defense & possession", "防守与球权", "Defensa y posesión", "रक्षा और गेंद पर नियंत्रण", "수비 및 볼 점유"],
    "Điểm ghi được": ["Points scored", "得分", "Puntos anotados", "बनाए गए अंक", "득점"],
    "Kiến tạo": ["Assists", "助攻", "Asistencias", "असिस्ट", "어시스트"],
    "Bắt bóng bật bảng": ["Rebounds", "篮板", "Rebotes", "रिबाउंड", "리바운드"],
    "Cướp bóng": ["Steals", "抢断", "Robos", "स्टील", "스틸"],
    "Chắn bóng": ["Blocks", "盖帽", "Tapones", "ब्लॉक", "블록"],
    "Yards chuyền": ["Passing yards", "传球码数", "Yardas de pase", "पासिंग यार्ड", "패싱 야드"],
    "Điểm để đối thủ ghi": ["Points allowed", "失分", "Puntos recibidos", "विरोधी के अंक", "실점"],
    "Tổng yards cho phép": ["Total yards allowed", "对手总码数", "Yardas totales permitidas", "विरोधी के कुल यार्ड", "총 허용 야드"],
    "Yards chuyền cho phép": ["Passing yards allowed", "对手传球码数", "Yardas de pase permitidas", "विरोधी के पासिंग यार्ड", "패싱 허용 야드"],
    "Yards chạy cho phép": ["Rushing yards allowed", "对手冲球码数", "Yardas terrestres permitidas", "विरोधी के रशिंग यार्ड", "러싱 허용 야드"],
    "Điểm dự kiến": ["Projected score", "预计比分", "Marcador previsto", "अनुमानित स्कोर", "예상 점수"],
    "Spread dự kiến": ["Projected spread", "预计让分", "Hándicap previsto", "अनुमानित स्प्रेड", "예상 핸디캡"],
    "Total dự kiến": ["Projected total", "预计总分", "Total previsto", "अनुमानित कुल अंक", "예상 총점"],
    "Nhà cái": ["Book", "庄家", "Casa", "बुक", "북메이커"],
    "🧪 Line mình": ["🧪 My line", "🧪 我的盘口", "🧪 Mi línea", "🧪 मेरी लाइन", "🧪 내 라인"],
    "Dự kiến": ["Projected", "预计", "Previsto", "अनुमानित", "예상"],
    "🧪 Line mình · chỉ theo dõi": ["🧪 My line · tracking only", "🧪 我的盘口 · 仅跟踪", "🧪 Mi línea · solo seguimiento", "🧪 मेरी लाइन · केवल ट्रैकिंग", "🧪 내 라인 · 추적용"],
    "Từ line cũ của nhà cái, kết quả các trận và số của ESPN. Lệch line không phải tín hiệu đặt kèo.": ["From the book's earlier lines, game results and ESPN's number. A gap to the line is not a betting signal.", "基于庄家此前的盘口、比赛结果和 ESPN 的数据。与盘口的差距不是下注信号。", "A partir de las líneas anteriores de la casa, los resultados y el número de ESPN. La diferencia con la línea no es una señal de apuesta.", "बुक की पिछली लाइनों, मैच के नतीजों और ESPN के आंकड़े से। लाइन से अंतर दांव का संकेत नहीं है।", "북메이커의 이전 라인, 경기 결과, ESPN 수치로 계산합니다. 라인과의 차이는 베팅 신호가 아닙니다."],
    "Back-test": ["Back-test", "回测", "Back-test", "बैक-टेस्ट", "백테스트"],
    "cách line đóng {gap} · sai số {own} (line {close}) · lệch 3+ {lean}": ["{gap} from the closing line · error {own} (line {close}) · 3+ apart {lean}", "距收盘盘口 {gap} · 误差 {own}（盘口 {close}）· 相差 3+ {lean}", "a {gap} de la línea de cierre · error {own} (línea {close}) · 3+ de diferencia {lean}", "क्लोज़िंग लाइन से {gap} · त्रुटि {own} (लाइन {close}) · 3+ अंतर {lean}", "마감 라인과 {gap} 차이 · 오차 {own} (라인 {close}) · 3+ 차이 {lean}"],
    "Từ 01/01": ["Since Jan 1", "自 1 月 1 日", "Desde el 1/1", "1 जनवरी से", "1월 1일부터"],
    "{n} trận · sai số {own} (line {close}) · lệch 3+ {lean}": ["{n} games · error {own} (line {close}) · 3+ apart {lean}", "{n} 场 · 误差 {own}（盘口 {close}）· 相差 3+ {lean}", "{n} partidos · error {own} (línea {close}) · 3+ de diferencia {lean}", "{n} मैच · त्रुटि {own} (लाइन {close}) · 3+ अंतर {lean}", "{n}경기 · 오차 {own} (라인 {close}) · 3+ 차이 {lean}"],
    "Cách tính trước trận": ["Pregame calculation", "赛前计算方法", "Cálculo previo al partido", "मैच से पहले की गणना", "경기 전 계산 방식"],
    "Chưa đủ số liệu điểm để dự báo.": ["Insufficient scoring data for a projection.", "得分数据不足，暂时无法预测。", "Faltan datos de anotación para hacer una proyección.", "अनुमान के लिए अंकों के पर्याप्त आँकड़े नहीं हैं।", "점수 데이터가 부족해 예측할 수 없습니다."],
    "Spread: xác suất thắng của ESPN đổi ra điểm. Total: trung bình điểm ghi được và điểm đối thủ cho phép của hai đội.": [
      "Spread: ESPN’s win probability converted to points. Total: the average of both teams’ points scored and points allowed by the opponent.",
      "让分：由 ESPN 胜率换算成分数。总分：两队场均得分与对手场均失分的平均值。",
      "Hándicap: la probabilidad de victoria de ESPN convertida en puntos. Total: la media de los puntos anotados por ambos equipos y los que recibe su rival.",
      "स्प्रेड: ESPN की जीत की संभावना को अंकों में बदला गया। कुल अंक: दोनों टीमों के बनाए अंकों और विरोधी के दिए अंकों का औसत।",
      "핸디캡: ESPN 승리 확률을 점수로 환산. 총점: 두 팀의 평균 득점과 상대 평균 실점의 평균."],
    "Sai số trung bình mùa 2026": ["Mean error, 2026 season", "2026 赛季平均误差", "Error medio, temporada 2026", "2026 सीज़न की औसत त्रुटि", "2026 시즌 평균 오차"],
    "Điểm dự kiến của mỗi đội là trung bình giữa số điểm đội đó ghi được và số điểm đối thủ cho phép mỗi trận.": [
      "Each team’s projected score averages its points scored per game and the opponent’s points allowed per game.",
      "每队的预计得分取该队场均得分与对手场均失分的平均值。",
      "La puntuación prevista de cada equipo es la media entre sus puntos anotados por partido y los puntos que recibe su rival por partido.",
      "हर टीम का अनुमानित स्कोर उसके प्रति मैच बनाए गए अंकों और विरोधी टीम के प्रति मैच दिए गए अंकों का औसत है।",
      "각 팀의 예상 점수는 해당 팀의 경기당 득점과 상대 팀의 경기당 실점의 평균입니다."
    ],
    "{count} lượt pick expert": ["Expert picks: {count}", "专家推荐数：{count}", "Pronósticos de expertos: {count}", "विशेषज्ञ पिक्स: {count}", "전문가 픽 {count}개"],
    "Đang tải dữ liệu…": ["Loading data…", "正在加载数据…", "Cargando datos…", "डेटा लोड हो रहा है…", "데이터를 불러오는 중…"],
    "Không tải được dữ liệu.": ["Could not load data.", "无法加载数据。", "No se pudieron cargar los datos.", "डेटा लोड नहीं हो सका।", "데이터를 불러오지 못했습니다."],
    "Thử lại": ["Try again", "重试", "Reintentar", "फिर से कोशिश करें", "다시 시도"],
    "Mở graphic": ["Show graphics", "展开图表", "Mostrar gráficos", "ग्राफ़िक दिखाएँ", "그래픽 보기"],
    "Đá banh": ["Soccer", "足球", "Fútbol", "फ़ुटबॉल", "축구"],
    "Phân tích": ["Analysis", "分析", "Análisis", "विश्लेषण", "분석"],
    "Mục chính": ["Main sections", "主要栏目", "Secciones principales", "मुख्य भाग", "주요 메뉴"],
    "Thu gọn graphic": ["Hide graphics", "收起图表", "Ocultar gráficos", "ग्राफ़िक छिपाएँ", "그래픽 숨기기"],
    "Kèo sắp tới": ["Upcoming picks", "即将开始的投注", "Próximas jugadas", "आगामी पिक्स", "예정 픽"],
    "Kèo 2H": ["Second-half picks", "下半场投注", "Jugadas del segundo tiempo", "दूसरे हाफ के पिक्स", "후반전 픽"],
    "Quy tắc": ["Rules", "规则", "Reglas", "नियम", "규칙"],
    "Tỷ lệ vé và tiền trên Yahoo Sports": ["Yahoo Sports bet and money shares", "Yahoo Sports 注单与投注金额占比", "Porcentajes de apuestas e importe en Yahoo Sports", "Yahoo Sports पर दांव और रकम का हिस्सा", "Yahoo Sports 베팅 건수 및 금액 비율"],
    "Ghi nhận vé {bets} · tiền {money}": ["Bets recorded {bets} · money recorded {money}", "注单记录于 {bets} · 金额记录于 {money}", "Apuestas registradas el {bets} · importe registrado el {money}", "दांव दर्ज {bets} · रकम दर्ज {money}", "베팅 건수 기록 {bets} · 베팅 금액 기록 {money}"],
    "Tỷ lệ picks và Coins tại Fliff": ["Fliff picks and Coins", "Fliff 选择与 Coins 占比", "Selecciones y Coins de Fliff", "Fliff पर पिक्स और Coins का हिस्सा", "Fliff 선택 및 Coins 비율"],
    "Ảnh chụp {time}": ["Captured {time}", "截图时间 {time}", "Captura del {time}", "स्क्रीनशॉट {time}", "화면 캡처 {time}"],
    "{times} (giờ ET giả định)": ["{times} (ET assumed)", "{times}（假定为美国东部时间）", "{times} (hora del Este supuesta)", "{times} (ET मानकर)", "{times} (미 동부 시간 추정)"],
    "% lượt chọn": ["Picks %", "选择占比", "% de selecciones", "पिक्स %", "선택 비율"],
    "Vé": ["Tickets", "注单", "Apuestas", "दांवों की संख्या", "베팅 건수"],
    "Tiền": ["Money", "投注金额", "Importe apostado", "दांव की रकम", "베팅 금액"],
    "Lượt chọn": ["Picks", "选择次数", "Selecciones", "चयन", "선택 수"],
    "Vé / tiền": ["Tickets / money", "注单 / 投注金额", "Apuestas / importe", "दांवों की संख्या / रकम", "베팅 건수 / 금액"],
    "Picks / Coins": ["Picks / Coins", "选择 / Coins", "Selecciones / Coins", "चयन / Coins", "선택 / Coins"],
    "Bảng so sánh nguồn": ["Source comparison table", "各来源对比表", "Tabla comparativa de fuentes", "स्रोतों की तुलना तालिका", "출처별 비교표"],
    "Vạch giữa 50%": ["50% midpoint", "50% 中线", "Línea central del 50%", "50% की मध्य रेखा", "50% 기준선"],
    "Theo dõi: {markets}": ["Coverage: {markets}", "跟踪盘口：{markets}", "Cobertura: {markets}", "कवरेज: {markets}", "수집 대상: {markets}"],
    "Chưa có tỷ lệ cho chỉ số này": ["No percentages available for this metric", "该指标暂无占比数据", "Sin porcentajes para este indicador", "इस आँकड़े के लिए प्रतिशत उपलब्ध नहीं है", "이 지표의 비율 데이터가 없습니다"],
    "Hai phía": ["Both sides", "双方", "Ambos lados", "दोनों पक्ष", "양측"],
    "% lượt chọn của thành viên": ["Member picks %", "会员选择占比", "% de selecciones de miembros", "सदस्यों की पसंद का %", "회원 선택 비율"],
    "Số lượt chọn": ["Pick count", "选择次数", "Número de selecciones", "चयनों की संख्या", "선택 수"],
    "Chưa công bố": ["Unpublished", "未公布", "Sin publicar", "प्रकाशित नहीं", "미공개"],
    "Lượt chọn cộng dồn qua các lần đổi line.": ["Picks include earlier lines.", "选择次数包含之前的盘口。", "Los recuentos incluyen líneas anteriores.", "गिनती में पिछली लाइनों के चयन भी शामिल हैं।", "이전 라인에서의 선택도 포함됩니다."],
    "* Tính bằng 100% trừ tỷ lệ phía được công bố.": ["* Calculated as 100% minus the published side.", "* 由 100% 减去已公布一方的比例得出。", "* Calculado como 100% menos el porcentaje publicado del otro lado.", "* दूसरे पक्ष के प्रकाशित प्रतिशत को 100% से घटाकर निकाला गया।", "* 100%에서 공개된 반대쪽 비율을 빼서 계산했습니다."],
    "Số liệu trong bài viết": ["Article snapshot", "文章中的数据", "Datos del artículo", "लेख में दिए आँकड़े", "기사에 실린 수치"],
    "Nguồn cập nhật {time}": ["Source updated {time}", "来源更新于 {time}", "Fuente actualizada el {time}", "स्रोत अपडेट {time}", "출처 업데이트 {time}"],
    "% Fliff Coins": ["Fliff Coins %", "Fliff Coins 占比", "% de Fliff Coins", "Fliff Coins %", "Fliff Coins 비율"],
    "{label} · picks {picks} · Coins {coins}": ["{label} · picks {picks} · Coins {coins}", "{label} · 选择 {picks} · Coins {coins}", "{label} · selecciones {picks} · Coins {coins}", "{label} · पिक्स {picks} · Coins {coins}", "{label} · 선택 {picks} · Coins {coins}"],
    "Split → kết quả": ["Splits → results", "投注比例 → 结果", "Splits → resultados", "स्प्लिट → नतीजे", "스플릿 → 결과"],
    "Lần đọc cuối trước giờ banh lăn · chấm theo line đóng cửa · n < 20 = chưa đủ mẫu": ["Last reading before kickoff · graded at the closing line · n < 20 = small sample", "开赛前最后一次读数 · 按收盘盘口结算 · n < 20 = 样本不足", "Última lectura antes del inicio · calificado con la línea de cierre · n < 20 = muestra pequeña", "शुरुआत से पहले की आखिरी रीडिंग · क्लोजिंग लाइन पर ग्रेड · n < 20 = छोटा नमूना", "킥오프 전 마지막 기록 · 마감 라인 기준 채점 · n < 20 = 표본 부족"],
    "Mọi giải": ["All leagues", "所有联赛", "Todas las ligas", "सभी लीग", "모든 리그"],
    "Mọi kèo": ["All markets", "所有盘口", "Todos los mercados", "सभी मार्केट", "모든 마켓"],
    "Mọi ngày": ["All days", "所有日期", "Todos los días", "सभी दिन", "모든 요일"],
    "Theo vé": ["Most tickets", "注单多数方", "Más boletos", "सबसे ज़्यादा टिकट", "티켓 다수"],
    "Theo tiền": ["Most money", "资金多数方", "Más dinero", "सबसे ज़्यादा पैसा", "금액 다수"],
    "🔥 Vé & tiền ≥ 70%": ["🔥 Tickets & money ≥ 70%", "🔥 注单和资金 ≥ 70%", "🔥 Boletos y dinero ≥ 70%", "🔥 टिकट और पैसा ≥ 70%", "🔥 티켓·금액 ≥ 70%"],
    "Tiền > vé 10+": ["Money > tickets 10+", "资金 > 注单 10+", "Dinero > boletos 10+", "पैसा > टिकट 10+", "금액 > 티켓 10+"],
    "Chưa có trận nào đã chấm": ["No graded games yet", "尚无已结算的比赛", "Aún no hay partidos calificados", "अभी कोई ग्रेड किया गया मैच नहीं", "아직 채점된 경기가 없습니다"],
    "Tỷ lệ vé và tiền tại DraftKings": ["DraftKings bet and money shares", "DraftKings 投注单与投注金额占比", "Porcentajes de apuestas e importe en DraftKings", "DraftKings पर दांव और रकम का हिस्सा", "DraftKings 베팅 건수 및 금액 비율"],
    "DraftKings cập nhật {time}": ["DraftKings updated {time}", "DraftKings 更新于 {time}", "Actualizado por DraftKings el {time}", "DraftKings अपडेट {time}", "DraftKings 업데이트 {time}"],
    "Ghi nhận lúc {time}": ["Recorded {time}", "记录于 {time}", "Registrado el {time}", "दर्ज किया गया {time}", "기록 시각 {time}"],
    "Ghi nhận lần đầu {time}": ["First recorded {time}", "首次记录 {time}", "Primer registro {time}", "पहली बार दर्ज {time}", "최초 기록 {time}"],
    "Các lần ghi trước ({count})": ["Earlier snapshots ({count})", "先前记录（{count}）", "Registros anteriores ({count})", "पिछले रिकॉर्ड ({count})", "이전 기록 ({count})"],
    "% số vé": ["Bets %", "投注单占比", "% de apuestas", "दांव %", "베팅 건수 %"],
    "% số tiền": ["Money %", "投注金额占比", "% del importe", "रकम %", "베팅 금액 %"],
    "Lựa chọn": ["Selection", "选项", "Selección", "चयन", "선택"],
    "Odds": ["Odds", "赔率", "Cuota", "ऑड्स", "배당률"],
    "Nghiên cứu": ["Research", "研究", "Investigación", "रिसर्च", "리서치"],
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
    "Mở bộ lọc, {count} bộ lọc đang dùng": ["Open filters, {count} active", "打开筛选，{count} 个筛选条件生效", "Abrir filtros, {count} activos", "फ़िल्टर खोलें, {count} सक्रिय", "필터 열기, {count}개 사용 중"],
    "Đóng bộ lọc, {count} bộ lọc đang dùng": ["Close filters, {count} active", "关闭筛选，{count} 个筛选条件生效", "Cerrar filtros, {count} activos", "फ़िल्टर बंद करें, {count} सक्रिय", "필터 닫기, {count}개 사용 중"],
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
    "Tất cả nguồn": ["All sources", "所有来源", "Todas las fuentes", "सभी स्रोत", "전체 출처"],
    "{n} nguồn độc lập": ["{n} independent sources", "{n} 个独立来源", "{n} fuentes independientes", "{n} स्वतंत्र स्रोत", "독립 출처 {n}곳"],
    "Tiền nhiều hơn vé {gap} điểm": ["Money share is {gap} points above ticket share", "资金占比高于注单占比 {gap} 个百分点", "El dinero supera a los boletos por {gap} puntos", "पैसा टिकटों से {gap} अंक ज़्यादा", "금액 비중이 티켓 비중보다 {gap}포인트 높음"],
    "vé trung bình lớn gấp {times} lần bên kia": ["average bet {times}× the other side's", "平均注额为另一方的 {times} 倍", "apuesta media {times}× la del otro lado", "औसत दांव दूसरी ओर का {times} गुना", "평균 베팅액이 반대쪽의 {times}배"],
    "{n} nguồn": ["{n} sources", "{n} 个来源", "{n} fuentes", "{n} स्रोत", "출처 {n}곳"],
    "Thay đổi từ {time}": ["Change since {time}", "自 {time} 起的变化", "Cambio desde {time}", "{time} से बदलाव", "{time} 이후 변화"],
    "{market}: {team}{opened} → {now}": ["{market}: {team}{opened} → {now}", "{market}：{team}{opened} → {now}", "{market}: {team}{opened} → {now}", "{market}: {team}{opened} → {now}", "{market}: {team}{opened} → {now}"],
    "PHỤC THÙ · {team} thua {score} ngày {date}": ["REVENGE · {team} lost {score} on {date}", "复仇 · {team} {date} 以 {score} 落败", "REVANCHA · {team} perdió {score} el {date}", "बदला · {team} {date} को {score} से हारी", "설욕 · {team} {date} {score} 패"],
    "ĐỘNG LỰC · {team} còn đua playoff ({chance}), {other} hết cơ hội": ["MOTIVATION · {team} still in the playoff race ({chance}), {other} out", "动力 · {team} 仍在争夺季后赛 ({chance})，{other} 已出局", "MOTIVACIÓN · {team} sigue en la pelea por playoffs ({chance}), {other} eliminado", "प्रेरणा · {team} अभी प्लेऑफ़ दौड़ में ({chance}), {other} बाहर", "동기 · {team} 플레이오프 경쟁 중 ({chance}), {other} 탈락"],
    "ĐỘNG LỰC · {team} còn đua playoff ({chance}), {other} gần chắc suất": ["MOTIVATION · {team} still in the playoff race ({chance}), {other} has nearly clinched", "动力 · {team} 仍在争夺季后赛 ({chance})，{other} 已锁定席位", "MOTIVACIÓN · {team} sigue en la pelea por playoffs ({chance}), {other} ya clasificado", "प्रेरणा · {team} अभी प्लेऑफ़ दौड़ में ({chance}), {other} पहले ही क्वालिफाई", "동기 · {team} 플레이오프 경쟁 중 ({chance}), {other} 진출 확정"],
    "💰 TIỀN > VÉ · {market} {team}: vé {tickets} · tiền {money} ({gap}) · {sources} nguồn": ["💰 MONEY > TICKETS · {market} {team}: tickets {tickets} · money {money} ({gap}) · {sources} sources", "💰 资金 > 注单 · {market} {team}：注单 {tickets} · 资金 {money}（{gap}）· {sources} 个来源", "💰 DINERO > BOLETOS · {market} {team}: boletos {tickets} · dinero {money} ({gap}) · {sources} fuentes", "💰 पैसा > टिकट · {market} {team}: टिकट {tickets} · पैसा {money} ({gap}) · {sources} स्रोत", "💰 금액 > 티켓 · {market} {team}: 티켓 {tickets} · 금액 {money} ({gap}) · 소스 {sources}개"],
    "💰 TIỀN > VÉ · Bên bạn {team}: vé {tickets} · tiền {money} ({gap}) · {sources} nguồn": ["💰 MONEY > TICKETS · Your side {team}: tickets {tickets} · money {money} ({gap}) · {sources} sources", "💰 资金 > 注单 · 你方 {team}：注单 {tickets} · 资金 {money}（{gap}）· {sources} 个来源", "💰 DINERO > BOLETOS · Tu lado {team}: boletos {tickets} · dinero {money} ({gap}) · {sources} fuentes", "💰 पैसा > टिकट · आपकी तरफ {team}: टिकट {tickets} · पैसा {money} ({gap}) · {sources} स्रोत", "💰 금액 > 티켓 · 내 쪽 {team}: 티켓 {tickets} · 금액 {money} ({gap}) · 소스 {sources}개"],
    "💰 TIỀN > VÉ · Bên kia {team}: vé {tickets} · tiền {money} ({gap}) · {sources} nguồn": ["💰 MONEY > TICKETS · Other side {team}: tickets {tickets} · money {money} ({gap}) · {sources} sources", "💰 资金 > 注单 · 对方 {team}：注单 {tickets} · 资金 {money}（{gap}）· {sources} 个来源", "💰 DINERO > BOLETOS · El otro lado {team}: boletos {tickets} · dinero {money} ({gap}) · {sources} fuentes", "💰 पैसा > टिकट · दूसरी तरफ {team}: टिकट {tickets} · पैसा {money} ({gap}) · {sources} स्रोत", "💰 금액 > 티켓 · 상대 쪽 {team}: 티켓 {tickets} · 금액 {money} ({gap}) · 소스 {sources}개"],
    "🔥 ĐÔNG ÁP ĐẢO · {market} {team}: vé {tickets} · tiền {money} · {sources} nguồn": ["🔥 HEAVY CROWD · {market} {team}: tickets {tickets} · money {money} · {sources} sources", "🔥 一边倒 · {market} {team}：注单 {tickets} · 资金 {money} · {sources} 个来源", "🔥 MAYORÍA ABRUMADORA · {market} {team}: boletos {tickets} · dinero {money} · {sources} fuentes", "🔥 भारी भीड़ · {market} {team}: टिकट {tickets} · पैसा {money} · {sources} स्रोत", "🔥 쏠림 · {market} {team}: 티켓 {tickets} · 금액 {money} · 소스 {sources}개"],
    "🔥 ĐÔNG ÁP ĐẢO · Bên bạn {team}: vé {tickets} · tiền {money} · {sources} nguồn": ["🔥 HEAVY CROWD · Your side {team}: tickets {tickets} · money {money} · {sources} sources", "🔥 一边倒 · 你方 {team}：注单 {tickets} · 资金 {money} · {sources} 个来源", "🔥 MAYORÍA ABRUMADORA · Tu lado {team}: boletos {tickets} · dinero {money} · {sources} fuentes", "🔥 भारी भीड़ · आपकी तरफ {team}: टिकट {tickets} · पैसा {money} · {sources} स्रोत", "🔥 쏠림 · 내 쪽 {team}: 티켓 {tickets} · 금액 {money} · 소스 {sources}개"],
    "🔥 ĐÔNG ÁP ĐẢO · Bên kia {team}: vé {tickets} · tiền {money} · {sources} nguồn": ["🔥 HEAVY CROWD · Other side {team}: tickets {tickets} · money {money} · {sources} sources", "🔥 一边倒 · 对方 {team}：注单 {tickets} · 资金 {money} · {sources} 个来源", "🔥 MAYORÍA ABRUMADORA · El otro lado {team}: boletos {tickets} · dinero {money} · {sources} fuentes", "🔥 भारी भीड़ · दूसरी तरफ {team}: टिकट {tickets} · पैसा {money} · {sources} स्रोत", "🔥 쏠림 · 상대 쪽 {team}: 티켓 {tickets} · 금액 {money} · 소스 {sources}개"],
    "Vé và tiền ≥ 70%": ["Tickets and money ≥ 70%", "注单和资金 ≥ 70%", "Boletos y dinero ≥ 70%", "टिकट और पैसा ≥ 70%", "티켓과 금액 ≥ 70%"],
    "Nghỉ: {away} {away_days} · {home} {home_days} ngày": ["Rest: {away} {away_days} · {home} {home_days} days", "休息：{away} {away_days} · {home} {home_days} 天", "Descanso: {away} {away_days} · {home} {home_days} días", "आराम: {away} {away_days} · {home} {home_days} दिन", "휴식: {away} {away_days} · {home} {home_days}일"],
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
    "Theo dõi": ["Track", "跟踪", "Seguimiento", "ट्रैक", "추적"],
    "Cách của bạn": ["Your method", "你的策略", "Tu método", "आपकी रणनीति", "내 전략"],
    "Bet của bạn": ["Your bet", "你的投注", "Tu apuesta", "आपकी बेट", "내 베팅"],
    "Vé của bạn": ["Your tickets", "您的投注单", "Tus boletos", "आपके टिकट", "내 베팅 티켓"],
    "Vé của bạn · {type}": ["Your ticket · {type}", "您的投注单 · {type}", "Tu boleto · {type}", "आपका टिकट · {type}", "내 베팅 티켓 · {type}"],
    "{result} · còn {count} kèo chờ": ["{result} · {count} pending leg(s)", "{result} · 还有 {count} 项待结算", "{result} · {count} selección pendiente", "{result} · {count} लेग लंबित", "{result} · 대기 {count}개"],
    "{issued} lúc phát · {current} hiện tại": ["{issued} when issued · {current} now", "发出时 {issued} · 当前 {current}", "{issued} al emitir · {current} ahora", "जारी होते समय {issued} · अभी {current}", "발행 시 {issued} · 현재 {current}"],
    "Parlay 4 đội": ["4-leg Parlay", "4 串 1", "Parlay de 4 selecciones", "4-लेग पार्ले", "4폴드 팔레이"],
    "Line pregame cố định": ["Fixed pregame line", "固定赛前盘口", "Línea pregame fija", "फिक्स्ड प्रीगेम लाइन", "고정 프리게임 라인"],
    "Risk": ["Risk", "风险", "Riesgo", "जोखिम", "위험"],
    "To win": ["To win", "可赢", "A ganar", "संभावित जीत", "예상 수익"],
    "Cần xem lại": ["Review", "需复核", "Revisar", "समीक्षा करें", "검토 필요"],
    "Đang theo dõi": ["Tracking", "跟踪中", "En seguimiento", "ट्रैक हो रहा है", "추적 중"],
    "{tickets} vé · Risk {risk} · To win {win}": ["{tickets} tickets · Risk {risk} · To win {win}", "{tickets} 张投注单 · 风险 {risk} · 可赢 {win}", "{tickets} boletos · Riesgo {risk} · A ganar {win}", "{tickets} टिकट · जोखिम {risk} · संभावित जीत {win}", "{tickets}개 티켓 · 위험 {risk} · 예상 수익 {win}"],
    "Kết quả hôm nay · {games} trận · {tickets} vé": ["Today's results · {games} games · {tickets} tickets", "今日结果 · {games} 场 · {tickets} 张投注单", "Resultados de hoy · {games} partidos · {tickets} boletos", "आज के नतीजे · {games} मैच · {tickets} टिकट", "오늘 결과 · {games}경기 · {tickets}개 티켓"],
    "{methods} kèo hệ thống: {wins} thắng – {losses} thua – {pushes} hòa · {tickets} vé của bạn": ["{methods} system picks: {wins} wins – {losses} losses – {pushes} pushes · {tickets} of your tickets", "{methods} 个系统投注：{wins} 胜 – {losses} 负 – {pushes} 走盘 · 您的 {tickets} 张投注单", "{methods} picks del sistema: {wins} ganadas – {losses} perdidas – {pushes} nulas · {tickets} boletos tuyos", "{methods} सिस्टम पिक्स: {wins} जीत – {losses} हार – {pushes} पुश · आपके {tickets} टिकट", "시스템 픽 {methods}개: {wins}승 – {losses}패 – {pushes}푸시 · 내 티켓 {tickets}개"],
    "Theo bên đông": ["Follow the majority", "跟随多数", "Seguir a la mayoría", "बहुमत को फ़ॉलो करें", "다수 따르기"],
    "Đánh ngược": ["Fade the majority", "反向多数", "Ir contra la mayoría", "बहुमत के विरुद्ध", "다수 반대"],
    "Chưa đủ mẫu": ["Not enough data", "样本不足", "Muestra insuficiente", "पर्याप्त नमूना नहीं", "표본 부족"],
    "Tránh": ["Avoid", "避开", "Evitar", "बचें", "피하기"],
    ", hay": [", or", "，或", ", o", ", या", ", 또는"],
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
    "Tỷ lệ thua": ["Loss rate", "输盘率", "Tasa de derrota", "हार दर", "패배율"],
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
    "Over": ["Over", "大分", "Más de", "ओवर", "오버"],
    "Under": ["Under", "小分", "Menos de", "अंडर", "언더"],
    "Hòa +{delta}%": ["Draw +{delta}%", "平局 +{delta}%", "Empate +{delta}%", "ड्रॉ +{delta}%", "무승부 +{delta}%"],
    "Over +{delta}%": ["Over +{delta}%", "大分 +{delta}%", "Más de +{delta}%", "ओवर +{delta}%", "오버 +{delta}%"],
    "Under +{delta}%": ["Under +{delta}%", "小分 +{delta}%", "Menos de +{delta}%", "अंडर +{delta}%", "언더 +{delta}%"],
    "Total {open}→{current}": ["Total {open}→{current}", "大小分 {open}→{current}", "Total {open}→{current}", "टोटल {open}→{current}", "토탈 {open}→{current}"],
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
    "{count} kèo": ["{count} picks", "{count} 个投注", "{count} jugadas", "{count} पिक्स", "{count}개 픽"],
    "{wins} thắng – {losses} thua": ["{wins} wins – {losses} losses", "{wins} 胜 – {losses} 负", "{wins} ganadas – {losses} perdidas", "{wins} जीत – {losses} हार", "{wins}승 – {losses}패"],
    "Đặt {count} kèo · tổng {units} unit": ["Bet {count} picks · {units} units total", "投注 {count} 注 · 共 {units} 单位", "Apostar {count} jugadas · {units} unidades en total", "{count} पिक्स पर बेट · कुल {units} यूनिट", "{count}개 베팅 · 총 {units}유닛"],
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
    "Spread đổi từ được cộng điểm sang chấp điểm": ["Spread moved from underdog to favorite", "让分从受让转为让分", "El spread pasó de no favorito a favorito", "स्प्रेड अंडरडॉग से फ़ेवरेट हो गया", "스프레드가 언더독에서 페이버릿으로 전환"],
    "line đầu S21 thấy → hiện tại": ["first line seen by S21 → current", "S21 首次记录盘口 → 当前", "primera línea vista por S21 → actual", "S21 की पहली देखी लाइन → मौजूदा", "S21 최초 확인 라인 → 현재"],
    "Prime game · khung giờ nhiều người xem": ["Prime game · high-viewership window", "焦点比赛 · 高收视时段", "Partido estelar · horario de mayor audiencia", "प्राइम गेम · अधिक दर्शकों वाला समय", "프라임 경기 · 시청자 많은 시간대"],
    "NFL: cửa sổ quốc gia chiều/tối · NCAAF: tối Fri–Sat · NBA: từ 8 PM ET. Lịch sử dùng đúng cách Mon–Fri theo, Sat–Sun ngược.": ["NFL: national afternoon/night windows · NCAAF: Fri–Sat nights · NBA: from 8 PM ET. History applies the method exactly: follow Mon–Fri, fade Sat–Sun.", "NFL：全国转播下午/晚间时段 · NCAAF：周五至周六晚间 · NBA：美东时间晚 8 点后。历史严格按此方法统计：周一至周五跟随，周六至周日反向。", "NFL: ventanas nacionales de tarde/noche · NCAAF: noches de vie.–sáb. · NBA: desde las 8 p. m. ET. El historial aplica exactamente el método: seguir lun.–vie. y contradecir sáb.–dom.", "NFL: राष्ट्रीय दोपहर/रात स्लॉट · NCAAF: शुक्र–शनि रात · NBA: रात 8 बजे ET के बाद। इतिहास में यही तरीका है: सोम–शुक्र फ़ॉलो, शनि–रवि फ़ेड।", "NFL: 전국 중계 오후/야간 · NCAAF: 금–토 야간 · NBA: 미 동부 오후 8시 이후. 기록은 월–금 다수 따르기, 토–일 반대로 정확히 적용합니다."],
    "Kèo sắp tới — side đa số expert đang chọn": ["Upcoming picks — side chosen by most experts", "即将开始 — 多数专家选择的一方", "Próximas jugadas — lado elegido por la mayoría de expertos", "आगामी पिक्स — अधिकतर विशेषज्ञों की चुनी साइड", "예정 픽 — 다수 전문가가 선택한 쪽"],
    "Tất cả trận có picks": ["All games with picks", "所有有投注的比赛", "Todos los partidos con jugadas", "पिक्स वाले सभी मैच", "픽이 있는 모든 경기"],
    "Quy tắc — nhìn nhanh": ["Rules — at a glance", "规则 — 快速查看", "Reglas — resumen", "नियम — एक नज़र में", "규칙 — 한눈에 보기"],
    "Mỗi quy tắc được ghi trước giờ đá rồi mới chấm kết quả.": ["Each rule is recorded before kickoff and graded afterward.", "每条规则都在开赛前记录，赛后再结算。", "Cada regla se registra antes del inicio y se califica después.", "हर नियम खेल शुरू होने से पहले दर्ज होता है और बाद में ग्रेड किया जाता है।", "각 규칙은 경기 전에 기록하고 이후 결과를 채점합니다."],
    "nghĩa là record live hiện có lời; chưa đủ mẫu vẫn chỉ là theo dõi.": ["means the live record is currently profitable; a small sample is still for tracking only.", "表示当前实时战绩盈利；样本不足时仍仅供观察。", "significa que el récord en vivo es rentable; con una muestra pequeña solo se observa.", "का अर्थ है कि लाइव रिकॉर्ड अभी लाभ में है; छोटा नमूना केवल निगरानी के लिए है।", "는 현재 라이브 기록이 수익 중이라는 뜻이며, 표본이 부족하면 관찰용입니다."],
    "Cách pick hiện tại": ["Current pick method", "当前选注策略", "Método de selección actual", "मौजूदा पिक तरीका", "현재 픽 방식"],
    "theo bên đông.": ["follow the majority.", "跟随多数。", "seguir a la mayoría.", "बहुमत को फ़ॉलो करें।", "다수를 따릅니다."],
    "· Theo bên có đa số từ 3 expert.": ["· Follow the majority with at least 3 experts on that side.", "· 至少 3 名专家支持多数方时，跟随多数方。", "· Seguir a la mayoría si al menos 3 expertos coinciden en ese lado.", "· बहुमत की तरफ़ कम से कम 3 विशेषज्ञ हों तो उसी तरफ़ जाएँ।", "· 다수 의견이 3명 이상이면 그쪽을 따릅니다."],
    "· Đánh ngược bên có đa số từ 5 expert.": ["· Fade the majority with at least 5 experts on that side.", "· 至少 5 名专家支持多数方时，选择相反一方。", "· Ir contra la mayoría si al menos 5 expertos coinciden en ese lado.", "· बहुमत की तरफ़ कम से कम 5 विशेषज्ञ हों तो उसके विरुद्ध जाएँ।", "· 다수 의견이 5명 이상이면 반대쪽을 택합니다."],
    "Mon–Fri · follow, ≥3 expert": ["Mon–Fri · follow, ≥3 experts", "周一至周五 · 跟随，≥3 名专家", "Lun.–vie. · seguir, ≥3 expertos", "सोम–शुक्र · साथ, ≥3 विशेषज्ञ", "월–금 · 다수 선택, 전문가 3명 이상"],
    "Mon–Fri · follow, ≥5 expert": ["Mon–Fri · follow, ≥5 experts", "周一至周五 · 跟随，≥5 名专家", "Lun.–vie. · seguir, ≥5 expertos", "सोम–शुक्र · साथ, ≥5 विशेषज्ञ", "월–금 · 다수 선택, 전문가 5명 이상"],
    "Sat–Sun · fade, ≥5 expert": ["Sat–Sun · fade, ≥5 experts", "周六至周日 · 反向，≥5 名专家", "Sáb.–dom. · ir en contra, ≥5 expertos", "शनि–रवि · उलट, ≥5 विशेषज्ञ", "토–일 · 반대 선택, 전문가 5명 이상"],
    "Từ 01/12:": ["From Dec 1:", "从 12 月 1 日起：", "Desde el 1/12:", "1/12 से:", "12월 1일부터:"],
    "chỉ hiện kèo có bên đông từ 5 expert.": ["show a pick only when the majority has at least 5 experts.", "仅显示多数方至少有 5 位专家的投注。", "mostrar una jugada solo cuando la mayoría tenga al menos 5 expertos.", "केवल तभी पिक दिखाएँ जब बहुमत में कम से कम 5 विशेषज्ञ हों।", "다수 쪽 전문가가 5명 이상인 픽만 표시합니다."],
    "Sat–Sun:": ["Sat–Sun:", "周六至周日：", "Sáb.–dom.:", "शनि–रवि:", "토–일:"],
    "đánh ngược bên đông.": ["fade the majority.", "反向多数。", "ir en contra de la mayoría.", "बहुमत के विपरीत जाएँ।", "다수 반대로 갑니다."],
    "Từ 29/11, Sat–Sun:": ["From Nov 29, Sat–Sun:", "从 11 月 29 日起，周六至周日：", "Desde el 29/11, sáb.–dom.:", "29/11 से, शनि–रवि:", "11월 29일부터 토–일:"],
    "chỉ theo bên đông khi ≥75% và có ít nhất 5 expert; còn lại không pick.": ["follow the majority only at ≥75% with at least 5 experts; otherwise no pick.", "仅当共识 ≥75% 且至少有 5 位专家时跟随多数；否则不投注。", "seguir a la mayoría solo con ≥75% y al menos 5 expertos; de lo contrario, no apostar.", "केवल ≥75% और कम से कम 5 विशेषज्ञ होने पर बहुमत को फ़ॉलो करें; अन्यथा पिक नहीं।", "75% 이상이고 전문가가 5명 이상일 때만 다수를 따르며, 그 외에는 픽하지 않습니다."],
    "Xem toàn bộ cách của bạn": ["View your full method", "查看完整策略", "Ver tu método completo", "अपनी पूरी रणनीति देखें", "내 전체 방식 보기"],
    "Các quy tắc đang kiểm chứng": ["Rules being validated", "正在验证的规则", "Reglas en validación", "जाँचे जा रहे नियम", "검증 중인 규칙"],
    "Xem bảng kỹ thuật": ["View technical table", "查看技术表", "Ver tabla técnica", "तकनीकी तालिका देखें", "기술 표 보기"],
    "Kèo đang chờ · đã ghi trước giờ đá": ["Pending picks · recorded before kickoff", "待结算投注 · 已在开赛前记录", "Jugadas pendientes · registradas antes del inicio", "लंबित पिक्स · खेल से पहले दर्ज", "대기 중 픽 · 경기 전에 기록됨"],
    "Research riêng tư": ["Private research", "私人研究", "Investigación privada", "निजी रिसर्च", "비공개 리서치"],
    "Nhập mã 4 số để mở nhật ký. Dữ liệu Research không nằm trong trang public.": ["Enter the 4-digit code to open the journal. Research data is not embedded in the public page.", "输入 4 位代码以打开日志。研究数据不会嵌入公开页面。", "Introduce el código de 4 dígitos para abrir el diario. Los datos de investigación no están en la página pública.", "जर्नल खोलने के लिए 4 अंकों का कोड डालें। रिसर्च डेटा सार्वजनिक पेज में एम्बेड नहीं है।", "4자리 코드를 입력해 기록을 여세요. 리서치 데이터는 공개 페이지에 포함되지 않습니다."],
    "Mã truy cập": ["Access code", "访问代码", "Código de acceso", "एक्सेस कोड", "접근 코드"],
    "Mở khóa": ["Unlock", "解锁", "Desbloquear", "अनलॉक", "잠금 해제"],
    "Đang mở…": ["Unlocking…", "正在解锁…", "Desbloqueando…", "खुल रहा है…", "여는 중…"],
    "Khóa lại": ["Lock again", "重新锁定", "Volver a bloquear", "फिर लॉक करें", "다시 잠그기"],
    "Nhật ký theo ngày": ["Daily journal", "每日日志", "Diario por día", "दैनिक जर्नल", "일별 기록"],
    "Nhật ký theo ngày · dữ kiện và giả thuyết được tách riêng.": ["Daily journal · observations and hypotheses are kept separate.", "每日日志 · 观察事实与假设分开记录。", "Diario por día · los datos y las hipótesis se mantienen separados.", "दैनिक जर्नल · तथ्य और परिकल्पनाएँ अलग रखी जाती हैं।", "일별 기록 · 관찰과 가설을 구분해 기록합니다."],
    "Điều đã học": ["What we learned", "学到的内容", "Lo aprendido", "सीखी गई बातें", "배운 점"],
    "Game đã ghi": ["Games logged", "已记录比赛", "Partidos registrados", "दर्ज गेम", "기록된 경기"],
    "Ghi chú nghiên cứu": ["Research note", "研究笔记", "Nota de investigación", "रिसर्च नोट", "리서치 메모"],
    "Giả thuyết": ["Hypothesis", "假设", "Hipótesis", "परिकल्पना", "가설"],
    "Quan sát:": ["Observation:", "观察：", "Observación:", "अवलोकन:", "관찰:"],
    "Giả thuyết:": ["Hypothesis:", "假设：", "Hipótesis:", "परिकल्पना:", "가설:"],
    "Cần kiểm tra:": ["To verify:", "待验证：", "Por verificar:", "जाँच आवश्यक:", "확인할 점:"],
    "Nhật ký riêng tư về game, quyết định và kết quả.": ["Private journal of games, decisions and results.", "比赛、决策与结果的私人日志。", "Diario privado de partidos, decisiones y resultados.", "गेम, फैसलों और नतीजों का निजी जर्नल।", "경기, 결정, 결과를 담은 비공개 기록입니다."],
    "Mở khóa để xem dữ kiện theo ngày. Quan sát và giả thuyết được ghi riêng để tránh kết luận hồi tố.": ["Unlock to view daily evidence. Observations and hypotheses are separated to avoid hindsight labeling.", "解锁后查看每日证据。观察与假设分开记录，以避免事后贴标签。", "Desbloquea para ver los datos diarios. Las observaciones y las hipótesis se separan para evitar conclusiones retrospectivas.", "दैनिक तथ्य देखने के लिए अनलॉक करें। बाद में मनमाना निष्कर्ष न निकालें, इसलिए अवलोकन और परिकल्पना अलग रखे गए हैं।", "일별 근거를 보려면 잠금을 해제하세요. 사후 해석을 피하도록 관찰과 가설을 구분합니다."],
    "Mã không đúng.": ["Incorrect code.", "代码不正确。", "Código incorrecto.", "कोड गलत है।", "코드가 올바르지 않습니다."],
    "Tạm khóa sau nhiều lần nhập sai.": ["Temporarily locked after repeated failures.", "多次输入错误，已暂时锁定。", "Bloqueado temporalmente tras varios intentos fallidos.", "कई गलत कोशिशों के बाद अस्थायी रूप से लॉक किया गया।", "여러 번 실패해 잠시 잠겼습니다."],
    "Không mở được Research.": ["Could not open Research.", "无法打开研究页。", "No se pudo abrir Investigación.", "रिसर्च नहीं खुल सका।", "리서치를 열 수 없습니다."],
    "Xem chi tiết kèo chờ": ["View pending-pick details", "查看待结算投注详情", "Ver detalles de jugadas pendientes", "लंबित पिक्स का विवरण देखें", "대기 픽 상세 보기"],
    "Kết quả gần nhất": ["Latest results", "最新结果", "Resultados recientes", "नवीनतम नतीजे", "최근 결과"],
    "Xem toàn bộ kết quả": ["View all results", "查看全部结果", "Ver todos los resultados", "सभी नतीजे देखें", "모든 결과 보기"],
    "Mọi kèo có từ 3 expert · không phải Cách của bạn": ["Every pick with 3+ experts · not Your method", "所有至少 3 位专家的投注 · 不是你的策略", "Todas las jugadas con 3+ expertos · no es tu método", "3+ विशेषज्ञों वाले सभी पिक · आपकी रणनीति नहीं", "전문가 3명 이상인 모든 픽 · 내 전략 아님"],
    "Mọi kèo có từ 3 expert · không phải Cách của bạn (từ 5 expert)": ["Every pick with 3+ experts · not Your method (5+ experts)", "所有至少 3 位专家的投注 · 不是你的策略（至少 5 位专家）", "Todas las jugadas con 3+ expertos · no es tu método (5+ expertos)", "3+ विशेषज्ञों वाले सभी पिक · आपकी रणनीति नहीं (5+ विशेषज्ञ)", "전문가 3명 이상인 모든 픽 · 내 전략 아님 (전문가 5명 이상)"],
    "Kèo đã qua — nhìn nhanh": ["Past picks — at a glance", "历史投注 — 快速查看", "Jugadas pasadas — resumen", "पिछले पिक्स — एक नज़र में", "지난 픽 — 한눈에 보기"],
    "Các số bên dưới thay đổi theo bộ lọc đang chọn.": ["The figures below change with the selected filters.", "下方数据会随所选筛选条件变化。", "Las cifras cambian según los filtros seleccionados.", "नीचे के आँकड़े चुने गए फ़िल्टर के अनुसार बदलते हैं।", "아래 수치는 선택한 필터에 따라 바뀝니다."],
    "Xem tất cả và biểu đồ": ["View all and chart", "查看全部及图表", "Ver todo y el gráfico", "सभी और चार्ट देखें", "전체 및 차트 보기"],
    "Thắng–thua theo tỷ lệ expert": ["Wins and losses by expert consensus", "按专家共识比例统计胜负", "Ganadas y perdidas por consenso de expertos", "विशेषज्ञ सहमति के अनुसार जीत-हार", "전문가 동의율별 승패"],
    "Kết quả thị trường tại closing line · chưa phải record bet": ["Market results at the closing line · not a betting record", "按收盘盘口计算的市场结果 · 并非投注战绩", "Resultados del mercado con la línea de cierre · no es un récord de apuestas", "क्लोज़िंग लाइन पर मार्केट नतीजे · यह बेटिंग रिकॉर्ड नहीं है", "클로징 라인 기준 시장 결과 · 베팅 기록이 아님"],
    "THEO DÕI": ["TRACKING", "跟踪中", "EN SEGUIMIENTO", "ट्रैकिंग", "추적 중"],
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
    "Theo dõi thực tế": ["Forward tracking", "后续表现跟踪", "Seguimiento prospectivo", "फ़ॉरवर्ड ट्रैकिंग", "향후 성과 추적"],
    "Spread: đội thua ATS 1H": ["Spread: the team that lost 1H ATS", "让分：上半场 ATS 输盘球队", "Spread: el equipo que perdió ATS en la 1.ª mitad", "स्प्रेड: पहले हाफ ATS हारने वाली टीम", "스프레드: 전반 ATS 패배 팀"],
    "→ chọn lại chính đội đó bằng line 2H": ["→ back that same team again at the 2H line", "→ 按下半场盘口继续选择同一球队", "→ volver a elegir ese mismo equipo con la línea de 2.ª mitad", "→ उसी टीम को दूसरे हाफ की लाइन पर फिर चुनें", "→ 같은 팀을 후반 라인으로 다시 선택"],
    "Total: 1H Under → 2H Over; 1H Over → 2H Under.": ["Total: 1H Under → 2H Over; 1H Over → 2H Under.", "总分：上半场小分 → 下半场大分；上半场大分 → 下半场小分。", "Total: Under en 1.ª → Over en 2.ª; Over en 1.ª → Under en 2.ª.", "टोटल: पहला हाफ अंडर → दूसरा हाफ ओवर; पहला हाफ ओवर → दूसरा हाफ अंडर।", "토탈: 전반 언더 → 후반 오버; 전반 오버 → 후반 언더."],
    "NBA, NCAAF và Total chỉ theo dõi, không tính là kèo đề xuất. Push hoặc thiếu line 1H/2H thật → không có kèo.": ["NBA, NCAAF and totals are tracking-only, not recommended bets. A push or missing real 1H/2H line means no bet.", "NBA、NCAAF 和总分仅供跟踪，不属于推荐投注。走盘或缺少真实上下半场盘口时不投注。", "NBA, NCAAF y los totales son solo de seguimiento, no apuestas recomendadas. Si hay push o falta una línea real de 1.ª/2.ª mitad, no hay apuesta.", "NBA, NCAAF और टोटल केवल ट्रैकिंग के लिए हैं, सुझाए गए बेट नहीं। पुश या असली 1H/2H लाइन न हो तो कोई बेट नहीं।", "NBA, NCAAF 및 토탈은 추적 전용이며 추천 베팅이 아닙니다. 푸시이거나 실제 전·후반 라인이 없으면 베팅하지 않습니다."],
    "Quy tắc hiệp hai": ["Second-half rules", "下半场规则", "Reglas de la segunda mitad", "दूसरे हाफ के नियम", "후반 규칙"],
    "Kết quả phương pháp hiệp hai": ["Second-half strategy results", "下半场策略结果", "Resultados de la estrategia de segunda mitad", "दूसरे हाफ की रणनीति के नतीजे", "후반 전략 결과"],
    "Kèo đề xuất hôm nay": ["Today's recommended bets", "今日推荐投注", "Apuestas recomendadas de hoy", "आज के सुझाए गए बेट", "오늘의 추천 베팅"],
    "Kết quả 2H hôm nay": ["Today's 2H results", "今日下半场结果", "Resultados 2H de hoy", "आज के 2H नतीजे", "오늘의 후반 결과"],
    "Bao gồm kèo đề xuất và theo dõi nghiên cứu. Kèo theo dõi được tính 1u ở odds -110.": ["Includes recommended bets and research tracking. Tracking records use 1u at -110 odds.", "包括推荐投注和研究跟踪。跟踪记录按 -110 赔率每注 1u 计算。", "Incluye apuestas recomendadas y seguimiento de estudio. Los registros de seguimiento usan 1u a cuota -110.", "इसमें सुझाए गए बेट और शोध ट्रैकिंग शामिल हैं। ट्रैकिंग रिकॉर्ड -110 ऑड्स पर 1u से गिने जाते हैं।", "추천 베팅과 연구 추적을 포함합니다. 추적 기록은 -110 배당에서 1u로 계산합니다."],
    "Chỉ NFL Spread thuộc chiến lược mặc định mới là kèo đề xuất 0,5u.": ["Only NFL spreads in the default strategy are 0.5u recommended bets.", "只有默认策略中的 NFL 让分属于 0.5u 推荐投注。", "Solo los spreads NFL de la estrategia predeterminada son apuestas recomendadas de 0,5u.", "डिफ़ॉल्ट रणनीति के केवल NFL स्प्रेड 0.5u सुझाए गए बेट हैं।", "기본 전략의 NFL 스프레드만 0.5u 추천 베팅입니다."],
    "Spread chọn lại chính đội thua ATS hiệp một bằng line 2H thật. Total, NBA và NCAAF chỉ theo dõi nghiên cứu.": ["The spread backs the same team that lost first-half ATS, using a real 2H line. Totals, NBA and NCAAF are research-only.", "让分按真实下半场盘口继续选择上半场 ATS 输盘的同一球队。总分、NBA 和 NCAAF 仅供研究跟踪。", "El spread vuelve a elegir al mismo equipo que perdió ATS en la primera mitad, con una línea 2H real. Totales, NBA y NCAAF son solo de estudio.", "स्प्रेड में पहले हाफ ATS हारने वाली उसी टीम को असली 2H लाइन पर फिर लिया जाता है। टोटल, NBA और NCAAF केवल शोध ट्रैकिंग हैं।", "스프레드는 실제 후반 라인으로 전반 ATS 패배 팀을 다시 선택합니다. 토탈, NBA, NCAAF는 연구용 추적만 합니다."],
    "{live} live · {halftime} halftime · {recommendations} kèo đề xuất": ["{live} live · {halftime} at halftime · {recommendations} recommended bets", "{live} 场进行中 · {halftime} 场中场 · {recommendations} 个推荐投注", "{live} en vivo · {halftime} al descanso · {recommendations} apuestas recomendadas", "{live} लाइव · {halftime} हाफटाइम · {recommendations} सुझाए गए बेट", "라이브 {live}경기 · 하프타임 {halftime}경기 · 추천 {recommendations}개"],
    "{count} chờ điểm": ["{count} waiting for score", "{count} 场等待比分", "{count} esperando marcador", "{count} स्कोर की प्रतीक्षा", "{count}경기 점수 대기"],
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
    "Kết quả 2H": ["2H results", "下半场结果", "Resultados 2H", "2H नतीजे", "후반 결과"],
    "Chưa có kèo đề xuất hôm nay.": ["No recommended bets today.", "今天没有推荐投注。", "No hay apuestas recomendadas hoy.", "आज कोई सुझाया गया बेट नहीं है।", "오늘 추천 베팅이 없습니다."],
    "Chưa có kèo đề xuất phù hợp bộ lọc.": ["No recommended bets match these filters.", "没有符合筛选条件的推荐投注。", "No hay apuestas recomendadas que coincidan con estos filtros.", "इन फ़िल्टर से मेल खाने वाला कोई सुझाया गया बेट नहीं है।", "필터에 맞는 추천 베팅이 없습니다."],
    "Chưa có record 2H hôm nay.": ["No 2H records today.", "今天还没有下半场记录。", "No hay registros 2H hoy.", "आज कोई 2H रिकॉर्ड नहीं है।", "오늘 후반 기록이 없습니다."],
    "Chưa có record 2H phù hợp bộ lọc.": ["No 2H records match these filters.", "没有符合筛选条件的下半场记录。", "No hay registros 2H que coincidan con estos filtros.", "इन फ़िल्टर से मेल खाने वाला कोई 2H रिकॉर्ड नहीं है।", "필터에 맞는 후반 기록이 없습니다."],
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
    "📌 PINNACLE · {market} {team}{pin} · DK {dk} · DK tốt hơn: {best}": ["📌 PINNACLE · {market} {team}{pin} · DK {dk} · better at DK: {best}", "📌 PINNACLE · {market} {team}{pin} · DK {dk} · DK 更优：{best}", "📌 PINNACLE · {market} {team}{pin} · DK {dk} · mejor en DK: {best}", "📌 PINNACLE · {market} {team}{pin} · DK {dk} · DK पर बेहतर: {best}", "📌 PINNACLE · {market} {team}{pin} · DK {dk} · DK가 유리: {best}"],
    "Line chưa đổi": ["Line has not moved", "盘口未变动", "La línea no se ha movido", "लाइन नहीं बदली", "라인 변동 없음"],
    "Line đổi": ["Line moves", "盘口变动", "Movimientos de línea", "लाइन बदलाव", "라인 변동"],
    "✓ cùng chiều line · ✗ ngược chiều": ["✓ with the move · ✗ against it", "✓ 与盘口同向 · ✗ 反向", "✓ a favor del movimiento · ✗ en contra", "✓ लाइन की दिशा में · ✗ उलटी दिशा में", "✓ 라인 방향 · ✗ 반대 방향"],
    "Trước đó": ["Before", "之前", "Antes", "पहले", "이전"],
    "Sau đó": ["After", "之后", "Después", "बाद", "이후"],
    "về {side}": ["toward {side}", "偏向 {side}", "hacia {side}", "{side} की ओर", "{side} 쪽으로"],
    "Σ theo giờ": ["Σ by hour", "Σ 按小时", "Σ por hora", "Σ घंटे के अनुसार", "Σ 시간별"],
    "Vé · tiền": ["Tickets · money", "注单 · 资金", "Tickets · dinero", "टिकट · पैसा", "티켓 · 금액"],
    "Vé · tiền lúc banh lăn": ["Tickets · money at kickoff", "开赛时注单 · 资金", "Tickets · dinero al inicio", "शुरुआत पर टिकट · पैसा", "킥오프 시 티켓 · 금액"],
    "Nguồn line": ["Line source", "盘口来源", "Fuente de la línea", "लाइन स्रोत", "라인 출처"],
    "Line chưa xác minh": ["Line unverified", "盘口尚未核实", "Línea sin verificar", "लाइन सत्यापित नहीं", "라인 미확인"],
    "Line điều chỉnh theo yêu cầu": ["Line adjusted at your request", "按您的要求调整盘口", "Línea ajustada a petición del usuario", "आपके अनुरोध पर समायोजित लाइन", "요청에 따라 조정된 라인"],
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
    "Vòng đầu": ["First round", "首轮", "Primera ronda", "पहला दौर", "1라운드"],
    "Tứ kết": ["Quarterfinals", "四分之一决赛", "Cuartos de final", "क्वार्टरफ़ाइनल", "8강"],
    "Bán kết": ["Semifinals", "半决赛", "Semifinales", "सेमीफ़ाइनल", "준결승"],
    "Chung kết": ["Championship", "决赛", "Final", "फ़ाइनल", "결승"],
    "Chưa chốt giờ": ["Time TBD", "时间待定", "Hora por confirmar", "समय तय होना बाकी है", "시간 미정"],
    "Đội thắng {bowl}": ["Winner of {bowl}", "{bowl} 胜者", "Ganador del {bowl}", "{bowl} का विजेता", "{bowl} 승자"],
    "Đã vào playoff": ["Clinched playoff berth", "已锁定季后赛席位", "Clasificado para los playoffs", "प्लेऑफ़ में जगह पक्की", "플레이오프 진출 확정"],
    "Đã bị loại": ["Eliminated", "已淘汰", "Eliminado", "बाहर", "탈락"],
    "Đang tranh suất": ["In the hunt", "争夺席位中", "En la lucha por un puesto", "जगह की दौड़ में", "진출 경쟁 중"],
    "Vô địch": ["Champion", "冠军", "Campeón", "चैंपियन", "우승"],
    "Vô địch bảng": ["Division champion", "分区冠军", "Campeón de división", "डिविज़न चैंपियन", "지구 우승"],
    "Trong nhánh đấu": ["In the bracket", "已入围对阵表", "En el cuadro", "ब्रैकेट में", "대진표 포함"],
    "Bảng xếp hạng tại ngày chọn đội và kết quả từng vòng là hai thông tin riêng. Seed là vị trí trong nhánh đấu.": ["Selection Day rankings and results by round are shown separately. The seed indicates a team’s position in the bracket.", "选拔日排名和各轮赛果分别列出。种子顺位表示球队在对阵表中的位置。", "La clasificación del día de selección y los resultados de cada ronda se muestran por separado. El número de serie indica la posición del equipo en el cuadro.", "चयन के दिन की रैंकिंग और हर दौर के नतीजे अलग-अलग दिखाए गए हैं। सीड से ब्रैकेट में टीम की जगह पता चलती है।", "선정일 순위와 라운드별 결과는 따로 표시됩니다. 시드는 대진표에서 팀의 위치를 나타냅니다."],
    "Thứ hạng hiện tại": ["Current ranking", "当前排名", "Posición actual", "मौजूदा रैंकिंग", "현재 순위"],
    "Hạt giống": ["Seed", "种子顺位", "Cabeza de serie", "सीड", "시드"],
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
    "Theo dõi — chưa đặt tiền": ["Track — no wager", "跟踪 — 不下注", "Seguimiento — sin apostar", "ट्रैकिंग — कोई बेट नहीं", "추적 — 베팅 안 함"],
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
    "Thời gian đến lần kiểm tra dữ liệu mới của site": ["Time until the site's next data refresh", "距网站下次数据刷新时间", "Tiempo hasta la próxima actualización de datos", "साइट के अगले डेटा रीफ़्रेश तक का समय", "사이트 다음 데이터 새로고침까지 남은 시간"],
    "Điều hướng": ["Navigation", "导航", "Navegación", "नेविगेशन", "탐색"],
    "Bảng xếp hạng và playoff": ["Standings and playoffs", "排名与季后赛", "Clasificación y playoffs", "स्टैंडिंग और प्लेऑफ़", "순위 및 플레이오프"],
    "Thống kê truy cập": ["Traffic statistics", "访问统计", "Estadísticas de tráfico", "ट्रैफ़िक आँकड़े", "트래픽 통계"],
    "Dự báo": ["Forecast", "预测", "Pronóstico", "पूर्वानुमान", "예측"],
    "Biểu đồ cả mùa": ["Full-season chart", "完整赛季图表", "Gráfico de toda la temporada", "पूरे सीज़न का चार्ट", "전체 시즌 차트"],
    "Cách của bạn cả mùa": ["Your full-season method", "你的全赛季策略", "Tu método de toda la temporada", "पूरे सीज़न की आपकी रणनीति", "내 전체 시즌 전략"],
    "Biểu đồ units tích lũy và drawdown": ["Cumulative units and drawdown chart", "累计单位与回撤图", "Gráfico de unidades acumuladas y caída", "संचयी यूनिट और ड्रॉडाउन चार्ट", "누적 유닛 및 낙폭 차트"],
    "Biểu đồ xu hướng theo tuần": ["Weekly trend chart", "每周趋势图", "Gráfico de tendencia semanal", "साप्ताहिक रुझान चार्ट", "주간 추세 차트"],
    "Trong tuần tính kết quả khi": ["On weekdays, results are based on", "工作日的结果按", "Entre semana, los resultados se calculan al", "कार्यदिवसों में नतीजे इस आधार पर हैं:", "평일 결과는 다음 기준으로 계산:"],
    "Cuối tuần tính kết quả khi": ["On weekends, results are based on", "周末的结果按", "Los fines de semana, los resultados se calculan al", "सप्ताहांत में नतीजे इस आधार पर हैं:", "주말 결과는 다음 기준으로 계산:"],
    "Ví dụ": ["For example", "例如", "Por ejemplo", "उदाहरण", "예시"],
    "nghĩa là phần lớn expert chọn cùng một bên. Trang này dùng các kèo đã chấm để trả lời: nên": ["means most experts chose the same side. This page uses graded picks to decide whether to", "表示大多数专家选择同一方。本页用已结算投注判断应该", "significa que la mayoría de expertos eligió el mismo lado. Esta página usa jugadas calificadas para decidir si conviene", "का अर्थ है कि अधिकतर विशेषज्ञों ने एक ही साइड चुनी। यह पेज ग्रेडेड पिक्स से तय करता है कि", "는 대부분 전문가가 같은 쪽을 골랐다는 뜻입니다. 이 페이지는 채점된 픽으로 다음 행동을 판단합니다:"],
    "Record + point differential + sân nhà + lịch còn lại. Division winners trước, sau đó 3 wildcards; tiebreak được xấp xỉ.": ["Record + point differential + home field + remaining schedule. Division winners first, then three wild cards; tiebreaks are approximated.", "战绩 + 净胜分 + 主场 + 剩余赛程。先排分区冠军，再排 3 个外卡；同分规则为近似计算。", "Récord + diferencial de puntos + localía + calendario restante. Primero los campeones de división y luego tres comodines; los desempates son aproximados.", "रिकॉर्ड + पॉइंट डिफरेंशियल + घरेलू मैदान + बाकी शेड्यूल। पहले डिवीजन विजेता, फिर तीन वाइल्ड कार्ड; टाईब्रेक अनुमानित हैं।", "기록 + 득실차 + 홈 경기 + 남은 일정. 디비전 우승팀 후 와일드카드 3팀이며 타이브레이커는 근사치입니다."],
    "CFP rank + record + point differential + đội đang dẫn conference. Auto-bid dùng 5 conference leaders cao nhất hiện tại.": ["CFP rank + record + point differential + current conference leaders. Auto-bids use the five highest-ranked conference leaders.", "CFP 排名 + 战绩 + 净胜分 + 当前联盟领头羊。自动席位采用目前排名最高的 5 个联盟领头羊。", "Ranking CFP + récord + diferencial de puntos + líderes actuales de conferencia. Los auto-bids usan los cinco líderes mejor clasificados.", "CFP रैंक + रिकॉर्ड + पॉइंट डिफरेंशियल + मौजूदा कॉन्फ़्रेंस लीडर। ऑटो-बिड शीर्ष पाँच कॉन्फ़्रेंस लीडर को मिलती है।", "CFP 순위 + 기록 + 득실차 + 현재 콘퍼런스 선두. 자동 진출은 순위가 가장 높은 콘퍼런스 선두 5팀입니다."],
    "30 picks gần nhất": ["Last 30 picks", "最近 30 个投注", "Últimas 30 jugadas", "पिछले 30 पिक्स", "최근 30픽"],
    "Nhà / Khách": ["Home / Away", "主场 / 客场", "Local / Visitante", "होम / अवे", "홈 / 원정"],
    "‹ Trước": ["‹ Previous", "‹ 上一页", "‹ Anterior", "‹ पिछला", "‹ 이전"],
    "Sau ›": ["Next ›", "下一页 ›", "Siguiente ›", "अगला ›", "다음 ›"],
    "Trang {page}/{pages} · {count} kèo": ["Page {page}/{pages} · {count} picks", "第 {page}/{pages} 页 · {count} 个投注", "Página {page}/{pages} · {count} jugadas", "पेज {page}/{pages} · {count} पिक्स", "{page}/{pages}페이지 · {count}픽"],
    "Line thị trường: {coverage} · proxy {count}": ["Market lines: {coverage} · proxy {count}", "市场盘口：{coverage} · 代理 {count}", "Líneas de mercado: {coverage} · proxy {count}", "मार्केट लाइन: {coverage} · प्रॉक्सी {count}", "시장 라인: {coverage} · 프록시 {count}"],
    "Đã loại {count} picks sau giờ đá": ["Excluded {count} picks posted after kickoff", "已排除开赛后发布的 {count} 个投注", "Se excluyeron {count} jugadas publicadas después del inicio", "किकऑफ़ के बाद आए {count} पिक्स हटाए गए", "경기 시작 후 등록된 {count}픽 제외"],
    "Tuổi line giữa: {age}": ["Median line age: {age}", "盘口年龄中位数：{age}", "Antigüedad mediana de la línea: {age}", "मीडियन लाइन आयु: {age}", "중앙 라인 경과 시간: {age}"],
    "Tỉ số & line: ESPN (miễn phí)": ["Scores & lines: ESPN (free)", "比分与盘口：ESPN（免费）", "Marcadores y líneas: ESPN (gratis)", "स्कोर और लाइन: ESPN (मुफ़्त)", "점수 및 라인: ESPN(무료)"],
    "{count} kèo có picks": ["{count} picks available", "{count} 个有投注的项目", "{count} jugadas disponibles", "{count} पिक्स उपलब्ध", "픽 있는 항목 {count}개"],
    "{count} kèo paper sắp tới": ["{count} upcoming paper picks", "{count} 个即将开始的模拟投注", "{count} jugadas de prueba próximas", "{count} आगामी पेपर पिक्स", "예정 페이퍼 픽 {count}개"],
    "Đã sao chép Zelle · 470-894-5321": ["Zelle copied · 470-894-5321", "已复制 Zelle · 470-894-5321", "Zelle copiado · 470-894-5321", "Zelle कॉपी किया · 470-894-5321", "Zelle 복사됨 · 470-894-5321"],
    "Cập nhật ": ["Updated ", "更新于 ", "Actualizado ", "अपडेट ", "업데이트 "],
    "{count} trận đã qua chưa có tỉ số": ["{count} past games are missing scores", "{count} 场已结束比赛缺少比分", "Faltan marcadores de {count} partidos pasados", "पिछले {count} मैचों के स्कोर नहीं हैं", "지난 경기 {count}개의 점수 누락"],
    "lỗi {time}": ["error {time}", "错误 {time}", "error {time}", "त्रुटि {time}", "오류 {time}"],
    "Đăng {date}": ["Posted {date}", "发布于 {date}", "Publicado {date}", "पोस्ट किया {date}", "게시 {date}"],
    "Sân trong nhà": ["Indoors", "室内场馆", "Bajo techo", "इनडोर", "실내 경기장"],
    "mưa {pct}%": ["rain {pct}%", "降雨 {pct}%", "lluvia {pct}%", "बारिश {pct}%", "비 {pct}%"],
    "gió {speed} mph": ["wind {speed} mph", "风速 {speed} mph", "viento {speed} mph", "हवा {speed} mph", "바람 {speed} mph"],
    "giật {speed}": ["gusts {speed}", "阵风 {speed}", "ráfagas {speed}", "झोंके {speed}", "돌풍 {speed}"],
    "gió": ["wind", "风", "viento", "हवा", "바람"],
    "vắng hết mùa": ["out for the season", "赛季报销", "baja toda la temporada", "पूरे सीज़न से बाहर", "시즌 아웃"],
    "không thi đấu": ["ruled out", "确定缺阵", "descartado", "नहीं खेलेंगे", "결장 확정"],
    "vẫn trong danh sách chấn thương": ["still on injured reserve", "仍在伤病名单", "sigue en la lista de lesionados", "अब भी चोट सूची में", "여전히 부상자 명단"],
    "khả năng ra sân thấp": ["doubtful", "出战成疑", "duda seria", "खेलने की संभावना कम", "출전 불투명"],
    "chưa chắc ra sân": ["questionable", "出战存疑", "en duda", "खेलना अनिश्चित", "출전 미정"],
    "chờ quyết định sát giờ": ["game-time decision", "赛前决定", "decisión a la hora del partido", "मैच से ठीक पहले फ़ैसला", "경기 직전 결정"],
    "tập hạn chế; cần theo dõi": ["limited practice; monitor", "有限训练；需关注", "práctica limitada; a seguir", "सीमित अभ्यास; नज़र रखें", "제한적 훈련; 지켜볼 것"],
    "nghỉ tập; cần theo dõi": ["missed practice; monitor", "缺席训练；需关注", "no entrenó; a seguir", "अभ्यास नहीं किया; नज़र रखें", "훈련 불참; 지켜볼 것"],
    "tập luyện đầy đủ": ["full practice", "全程训练", "práctica completa", "पूरा अभ्यास", "정상 훈련"],
    "được xác nhận sẵn sàng thi đấu": ["cleared to play", "确认可以出战", "habilitado para jugar", "खेलने के लिए फ़िट घोषित", "출전 확정"],
    "dự kiến có thể thi đấu": ["expected to play", "预计可以出战", "se espera que juegue", "खेलने की उम्मीद", "출전 예상"],
    "theo side có tiền lớn": ["follow the side with the bigger money", "跟随大额资金一方", "seguir el lado con más dinero", "बड़े पैसे वाली साइड के साथ", "큰돈이 몰린 쪽 따라가기"],
    "theo đa số": ["follow the majority", "跟随多数", "seguir a la mayoría", "बहुमत के साथ", "다수 따라가기"],
    "không đồng thuận": ["split", "意见不一", "dividido", "बंटा हुआ", "의견 갈림"],
    "đồng thuận": ["unanimous", "一致", "unánime", "सर्वसम्मत", "만장일치"],
    "gió mạnh": ["strong wind", "强风", "viento fuerte", "तेज़ हवा", "강풍"],
    "mưa": ["rain", "降雨", "lluvia", "बारिश", "비"],
    "rất lạnh": ["very cold", "严寒", "mucho frío", "बहुत ठंड", "매우 추움"],
    "Có lợi nhẹ ({factors} → ít điểm)": ["Slightly favorable ({factors} → fewer points)", "略有利（{factors} → 得分更少）", "Ligeramente favorable ({factors} → menos puntos)", "थोड़ा अनुकूल ({factors} → कम अंक)", "약간 유리({factors} → 낮은 득점)"],
    "Bất lợi nhẹ ({factors} → ít điểm)": ["Slightly unfavorable ({factors} → fewer points)", "略不利（{factors} → 得分更少）", "Ligeramente desfavorable ({factors} → menos puntos)", "थोड़ा प्रतिकूल ({factors} → कम अंक)", "약간 불리({factors} → 낮은 득점)"],
    "Chọn thắng trận · {count} chuyên gia": ["Game winner · {count} experts", "胜负选择 · {count} 位专家", "Ganador del partido · {count} expertos", "मैच विजेता · {count} विशेषज्ञ", "경기 승자 · 전문가 {count}명"],
    "Chưa có playoff picture": ["No playoff picture yet", "暂无季后赛形势", "Aún no hay panorama de playoffs", "अभी प्लेऑफ़ स्थिति नहीं है", "아직 플레이오프 구도 없음"],
    "Chưa có dữ liệu đã lưu": ["No saved data yet", "暂无已保存数据", "Aún no hay datos guardados", "अभी सहेजा हुआ डेटा नहीं है", "아직 저장된 데이터 없음"],
    "Chưa có dự báo đã lưu": ["No saved forecast yet", "暂无已保存预测", "Aún no hay pronóstico guardado", "अभी सहेजा हुआ पूर्वानुमान नहीं है", "아직 저장된 예측 없음"],
    "Sân trong nhà · không ảnh hưởng thời tiết": ["Indoors · no weather impact", "室内 · 不受天气影响", "Bajo techo · sin impacto del clima", "इनडोर · मौसम का असर नहीं", "실내 · 날씨 영향 없음"],
    "Trận cũ này chưa có snapshot trước trận.": ["This past game has no pregame snapshot.", "这场历史比赛没有赛前快照。", "Este partido pasado no tiene captura previa.", "इस पुराने मैच का प्रीगेम स्नैपशॉट नहीं है।", "이 지난 경기에는 경기 전 스냅샷이 없습니다."],
    "Game này chưa có snapshot trước trận.": ["This game has no pregame snapshot.", "本场比赛没有赛前快照。", "Este partido no tiene captura previa.", "इस मैच का प्रीगेम स्नैपशॉट नहीं है।", "이 경기에는 경기 전 스냅샷이 없습니다."],
    "So sánh trước trận → kết quả": ["Pregame comparison → result", "赛前对比 → 结果", "Comparación previa → resultado", "प्रीगेम तुलना → नतीजा", "경기 전 비교 → 결과"],
    "Tín hiệu trước trận": ["Pregame signals", "赛前信号", "Señales previas", "प्रीगेम संकेत", "경기 전 신호"],
    "Đúng số then chốt {number} — dễ hòa (push)": ["Exactly on key number {number} — push risk", "正好落在关键分 {number} — 容易走盘", "Justo en el número clave {number} — riesgo de push", "मुख्य नंबर {number} पर ठीक — पुश का जोखिम", "핵심 숫자 {number} 정각 — 푸시 위험"],
    "Nhận {line}: qua được số then chốt {number}": ["Getting {line}: clears key number {number}", "受让 {line}：跨过关键分 {number}", "Recibe {line}: supera el número clave {number}", "{line} मिल रहा है: मुख्य नंबर {number} पार", "{line} 수혜: 핵심 숫자 {number} 통과"],
    "Nhận {line}: thiếu nửa điểm so với số then chốt {number}": ["Getting {line}: half a point short of key number {number}", "受让 {line}：比关键分 {number} 少 0.5", "Recibe {line}: queda medio punto por debajo del número clave {number}", "{line} मिल रहा है: मुख्य नंबर {number} से आधा अंक कम", "{line} 수혜: 핵심 숫자 {number}보다 0.5 부족"],
    "Chấp {line}: dưới số then chốt {number}": ["Laying {line}: below key number {number}", "让 {line}：低于关键分 {number}", "Da {line}: por debajo del número clave {number}", "{line} दे रहा है: मुख्य नंबर {number} से नीचे", "{line} 핸디: 핵심 숫자 {number} 미만"],
    "Chấp {line}: phải thắng qua số then chốt {number}": ["Laying {line}: must win past key number {number}", "让 {line}：必须赢过关键分 {number}", "Da {line}: debe superar el número clave {number}", "{line} दे रहा है: मुख्य नंबर {number} से ज्यादा जीतना होगा", "{line} 핸디: 핵심 숫자 {number}를 넘겨야 함"],
    "Tuần này Mon–Fri": ["This week Mon–Fri", "本周一至周五", "Esta semana lun.–vie.", "इस सप्ताह सोम–शुक्र", "이번 주 월–금"],
    "Cuối tuần này Sat–Sun": ["This weekend Sat–Sun", "本周末", "Este fin de semana sáb.–dom.", "इस सप्ताहांत शनि–रवि", "이번 주말 토–일"],
    "Mon–Fri · follow": ["Mon–Fri · follow", "周一至周五 · 跟随", "Lun.–vie. · seguir", "सोम–शुक्र · फ़ॉलो", "월–금 · 따르기"],
    "Sat–Sun · follow ≥75%, ≥5 expert": ["Sat–Sun · follow ≥75%, ≥5 experts", "周六至周日 · 跟随 ≥75%、≥5 位专家", "Sáb.–dom. · seguir ≥75 %, ≥5 expertos", "शनि–रवि · फ़ॉलो ≥75%, ≥5 विशेषज्ञ", "토–일 · 따르기 ≥75%, 전문가 ≥5명"],
    "Sat–Sun · fade spread": ["Sat–Sun · fade spread", "周六至周日 · 反向让分", "Sáb.–dom. · ir contra el spread", "शनि–रवि · स्प्रेड फ़ेड", "토–일 · 스프레드 반대"],
    "{period} · pick tương đương {bucket}%: {games} trận · {wins} thắng · {losses} thua": ["{period} · similar {bucket}% picks: {games} games · {wins} wins · {losses} losses", "{period} · 相似 {bucket}% 投注：{games} 场 · {wins} 胜 · {losses} 负", "{period} · jugadas similares de {bucket} %: {games} partidos · {wins} ganadas · {losses} perdidas", "{period} · {bucket}% जैसे पिक: {games} मैच · {wins} जीत · {losses} हार", "{period} · 유사 {bucket}% 픽: {games}경기 · {wins}승 · {losses}패"],
    "{period} · pick tương đương {bucket}%: {games} trận · {wins} thắng · {losses} thua · {pushes} hòa": ["{period} · similar {bucket}% picks: {games} games · {wins} wins · {losses} losses · {pushes} pushes", "{period} · 相似 {bucket}% 投注：{games} 场 · {wins} 胜 · {losses} 负 · {pushes} 走盘", "{period} · jugadas similares de {bucket} %: {games} partidos · {wins} ganadas · {losses} perdidas · {pushes} nulas", "{period} · {bucket}% जैसे पिक: {games} मैच · {wins} जीत · {losses} हार · {pushes} पुश", "{period} · 유사 {bucket}% 픽: {games}경기 · {wins}승 · {losses}패 · {pushes}푸시"],
    "Lịch sử mùa NFL/NCAAF ({period}, pick_count) · {bucket}%: {games} trận · {wins} thắng · {losses} thua": ["NFL/NCAAF season history ({period}, pick count) · {bucket}%: {games} games · {wins} wins · {losses} losses", "NFL/NCAAF 赛季历史（{period}，投注数）· {bucket}%：{games} 场 · {wins} 胜 · {losses} 负", "Historial de temporada NFL/NCAAF ({period}, número de picks) · {bucket} %: {games} partidos · {wins} ganadas · {losses} perdidas", "NFL/NCAAF सीज़न इतिहास ({period}, पिक गिनती) · {bucket}%: {games} मैच · {wins} जीत · {losses} हार", "NFL/NCAAF 시즌 기록({period}, 픽 수) · {bucket}%: {games}경기 · {wins}승 · {losses}패"],
    "Lịch sử mùa NFL/NCAAF ({period}, pick_count) · {bucket}%: {games} trận · {wins} thắng · {losses} thua · {pushes} hòa": ["NFL/NCAAF season history ({period}, pick count) · {bucket}%: {games} games · {wins} wins · {losses} losses · {pushes} pushes", "NFL/NCAAF 赛季历史（{period}，投注数）· {bucket}%：{games} 场 · {wins} 胜 · {losses} 负 · {pushes} 走盘", "Historial de temporada NFL/NCAAF ({period}, número de picks) · {bucket} %: {games} partidos · {wins} ganadas · {losses} perdidas · {pushes} nulas", "NFL/NCAAF सीज़न इतिहास ({period}, पिक गिनती) · {bucket}%: {games} मैच · {wins} जीत · {losses} हार · {pushes} पुश", "NFL/NCAAF 시즌 기록({period}, 픽 수) · {bucket}%: {games}경기 · {wins}승 · {losses}패 · {pushes}푸시"],
    "PLAYOFF NÓNG · Đội bạn {mine_abbr} {mine_record} · {mine_place}{mine_chance} | Đối thủ {opponent_abbr} {opponent_record} · {opponent_place}{opponent_chance}": ["PLAYOFF RACE · Your team {mine_abbr} {mine_record} · {mine_place}{mine_chance} | Opponent {opponent_abbr} {opponent_record} · {opponent_place}{opponent_chance}", "季后赛热点 · 你的球队 {mine_abbr} {mine_record} · {mine_place}{mine_chance} | 对手 {opponent_abbr} {opponent_record} · {opponent_place}{opponent_chance}", "CARRERA DE PLAYOFFS · Tu equipo {mine_abbr} {mine_record} · {mine_place}{mine_chance} | Rival {opponent_abbr} {opponent_record} · {opponent_place}{opponent_chance}", "प्लेऑफ़ रेस · आपकी टीम {mine_abbr} {mine_record} · {mine_place}{mine_chance} | विरोधी {opponent_abbr} {opponent_record} · {opponent_place}{opponent_chance}", "플레이오프 경쟁 · 내 팀 {mine_abbr} {mine_record} · {mine_place}{mine_chance} | 상대 {opponent_abbr} {opponent_record} · {opponent_place}{opponent_chance}"],
    "seed #{seed}": ["seed #{seed}", "种子 #{seed}", "cabeza de serie #{seed}", "सीड #{seed}", "시드 #{seed}"],
    "ngoài field": ["outside the playoff field", "季后赛区外", "fuera del cuadro", "फ़ील्ड से बाहर", "진출권 밖"],
    "EXPERT THEO NGÀY · {name} đang thua {streak} liên tiếp": ["EXPERT BY DAY · {name} has lost {streak} straight", "按日期的专家 · {name} 已连败 {streak} 场", "EXPERTO POR DÍA · {name} lleva {streak} derrotas seguidas", "दिन के हिसाब से विशेषज्ञ · {name} लगातार {streak} हार", "요일별 전문가 · {name} {streak}연패 중"],
    "EXPERT THEO NGÀY · {name} đang thua {streak} liên tiếp · lịch sử {rate} (n={sample})": ["EXPERT BY DAY · {name} has lost {streak} straight · history {rate} (n={sample})", "按日期的专家 · {name} 已连败 {streak} 场 · 历史 {rate} (n={sample})", "EXPERTO POR DÍA · {name} lleva {streak} derrotas seguidas · historial {rate} (n={sample})", "दिन के हिसाब से विशेषज्ञ · {name} लगातार {streak} हार · इतिहास {rate} (n={sample})", "요일별 전문가 · {name} {streak}연패 중 · 기록 {rate} (n={sample})"],
    "EXPERT THEO NGÀY · {name} cuối tuần đang xanh {units}": ["EXPERT BY DAY · {name} is profitable on weekends at {units}", "按日期的专家 · {name} 周末盈利 {units}", "EXPERTO POR DÍA · {name} está en positivo los fines de semana con {units}", "दिन के हिसाब से विशेषज्ञ · {name} सप्ताहांत पर {units} लाभ में", "요일별 전문가 · {name} 주말 {units} 수익 중"],
    "EXPERT THEO NGÀY · {name} cuối tuần đang xanh {units} · lịch sử {rate} (n={sample})": ["EXPERT BY DAY · {name} is profitable on weekends at {units} · history {rate} (n={sample})", "按日期的专家 · {name} 周末盈利 {units} · 历史 {rate} (n={sample})", "EXPERTO POR DÍA · {name} está en positivo los fines de semana con {units} · historial {rate} (n={sample})", "दिन के हिसाब से विशेषज्ञ · {name} सप्ताहांत पर {units} लाभ में · इतिहास {rate} (n={sample})", "요일별 전문가 · {name} 주말 {units} 수익 중 · 기록 {rate} (n={sample})"],
    "ĐÁM ĐÔNG ĐANG XANH · {bucket}% expert cùng phía · {wins}-{losses} · Win {rate} · ROI {roi}": ["PROFITABLE CONSENSUS · {bucket}% of experts on one side · {wins}-{losses} · Win {rate} · ROI {roi}", "盈利中的共识 · {bucket}% 专家同边 · {wins}-{losses} · 胜率 {rate} · ROI {roi}", "CONSENSO RENTABLE · {bucket} % de expertos del mismo lado · {wins}-{losses} · Victorias {rate} · ROI {roi}", "लाभदायक सहमति · {bucket}% विशेषज्ञ एक साइड · {wins}-{losses} · जीत {rate} · ROI {roi}", "수익 중인 컨센서스 · 전문가 {bucket}% 같은 쪽 · {wins}-{losses} · 승률 {rate} · ROI {roi}"],
    "Dự báo cover {pick}{line}: {chance} ({count} kèo tương tự) — chưa kiểm chứng": ["Cover forecast {pick}{line}: {chance} ({count} similar picks) — not validated", "赢盘预测 {pick}{line}：{chance}（{count} 个相似投注）— 未验证", "Pronóstico de cobertura {pick}{line}: {chance} ({count} jugadas similares) — sin validar", "कवर पूर्वानुमान {pick}{line}: {chance} ({count} समान पिक) — अप्रमाणित", "커버 예측 {pick}{line}: {chance}(유사 {count}픽) — 미검증"],
    "Line chạy về phía bạn: mở {opened} → nay {current}": ["Line moved toward your side: opened {opened} → now {current}", "盘口向你这边移动：开盘 {opened} → 现在 {current}", "La línea se movió hacia tu lado: abrió {opened} → ahora {current}", "लाइन आपकी साइड की ओर: ओपन {opened} → अब {current}", "라인이 내 쪽으로 이동: 오픈 {opened} → 현재 {current}"],
    "Line chạy ngược bạn: mở {opened} → nay {current}": ["Line moved against your side: opened {opened} → now {current}", "盘口向你的反方移动：开盘 {opened} → 现在 {current}", "La línea se movió contra tu lado: abrió {opened} → ahora {current}", "लाइन आपकी साइड के खिलाफ़: ओपन {opened} → अब {current}", "라인이 내 반대로 이동: 오픈 {opened} → 현재 {current}"],
    "Đội bạn sau tuần nghỉ ({own} ngày, đối thủ {opponent})": ["Your team is coming off a bye ({own} days, opponent {opponent})", "你的球队刚轮空（休息 {own} 天，对手 {opponent}）", "Tu equipo viene de descanso ({own} días, rival {opponent})", "आपकी टीम बाई से लौटी ({own} दिन, विरोधी {opponent})", "내 팀 바이 위크 후({own}일, 상대 {opponent})"],
    "Đối thủ sau tuần nghỉ ({opponent} ngày, đội bạn {own})": ["Opponent is coming off a bye ({opponent} days, your team {own})", "对手刚轮空（休息 {opponent} 天，你的球队 {own}）", "El rival viene de descanso ({opponent} días, tu equipo {own})", "विरोधी बाई से लौटा ({opponent} दिन, आपकी टीम {own})", "상대 팀 바이 위크 후({opponent}일, 내 팀 {own})"],
    "Đội bạn nghỉ nhiều hơn: {own} so với {opponent} ngày": ["Your team has more rest: {own} vs {opponent} days", "你的球队休息更多：{own} 天对 {opponent} 天", "Tu equipo tiene más descanso: {own} frente a {opponent} días", "आपकी टीम को ज्यादा आराम: {own} बनाम {opponent} दिन", "내 팀 휴식 우세: {own}일 vs {opponent}일"],
    "Đội bạn nghỉ ít hơn: {own} so với {opponent} ngày": ["Your team has less rest: {own} vs {opponent} days", "你的球队休息更少：{own} 天对 {opponent} 天", "Tu equipo tiene menos descanso: {own} frente a {opponent} días", "आपकी टीम को कम आराम: {own} बनाम {opponent} दिन", "내 팀 휴식 열세: {own}일 vs {opponent}일"],
    "{team} · {player} đá chính thay {starter} · Thành tích khi đá chính ở mùa chính thức: sự nghiệp {career} · Mùa {season}: {record}, ATS {ats} · Chuyền {passing}, {yards} yd, {td} TD, {interceptions} INT · {sacks} lần bị sack": [
      "{team} · {player} starts in place of {starter} · Regular season starts: {career} career · {season}: {record}, ATS {ats} · Passing {passing}, {yards} yd, {td} TD, {interceptions} INT · Sacked {sacks} times",
      "{team} · {player} 代替 {starter} 首发 · 常规赛首发战绩：生涯 {career} · {season} 赛季：{record}，ATS {ats} · 传球 {passing}，{yards} 码，{td} TD，{interceptions} INT · 被擒杀 {sacks} 次",
      "{team} · {player} será titular en lugar de {starter} · Como titular en temporada regular: {career} en su carrera · {season}: {record}, ATS {ats} · Pases {passing}, {yards} yd, {td} TD, {interceptions} INT · {sacks} capturas sufridas",
      "{team} · {starter} की जगह {player} शुरुआत करेंगे · नियमित सीज़न में बतौर स्टार्टर करियर {career} · {season}: {record}, ATS {ats} · पास {passing}, {yards} गज, {td} TD, {interceptions} INT · {sacks} बार सैक हुए",
      "{team} · {starter} 대신 {player} 선발 · 정규 시즌 선발 통산 {career} · {season} 시즌 {record}, ATS {ats} · 패스 {passing}, {yards}야드, {td} TD, {interceptions} INT · 색 허용 {sacks}회"
    ],
    "QB DỰ BỊ · {label}: {replacement} thay {starter}{status}": ["BACKUP QB · {label}: {replacement} replaces {starter}{status}", "替补四分卫 · {label}：{replacement} 顶替 {starter}{status}", "QB SUPLENTE · {label}: {replacement} sustituye a {starter}{status}", "बैकअप QB · {label}: {starter}{status} की जगह {replacement}", "백업 QB · {label}: {replacement}, {starter}{status} 대신 출전"],
    "QB dự bị": ["Backup QB", "替补四分卫", "QB suplente", "बैकअप QB", "백업 QB"],
    "PHỤC THÙ · Đội bạn thua {score} ngày {date}": ["REVENGE · Your team lost {score} on {date}", "复仇 · 你的球队 {date} 以 {score} 落败", "REVANCHA · Tu equipo perdió {score} el {date}", "बदला · आपकी टीम {date} को {score} से हारी", "설욕전 · 내 팀이 {date}에 {score}로 패배"],
    "PHỤC THÙ · Đối thủ thua {score} ngày {date}": ["REVENGE · Opponent lost {score} on {date}", "复仇 · 对手 {date} 以 {score} 落败", "REVANCHA · El rival perdió {score} el {date}", "बदला · विरोधी टीम {date} को {score} से हारी", "설욕전 · 상대 팀이 {date}에 {score}로 패배"],
    "ĐỘNG LỰC · Đội bạn còn đua playoff ({mine_chance}), đối thủ hết cơ hội": ["MOTIVATION · Your team is still in the playoff race ({mine_chance}), the opponent is out", "战意 · 你的球队仍在争夺季后赛（{mine_chance}），对手已无缘", "MOTIVACIÓN · Tu equipo sigue en la pelea por playoffs ({mine_chance}), el rival está fuera", "प्रेरणा · आपकी टीम अभी प्लेऑफ़ दौड़ में है ({mine_chance}), विरोधी बाहर है", "동기 · 내 팀은 아직 플레이오프 경쟁 중({mine_chance}), 상대는 탈락"],
    "ĐỘNG LỰC · Đội bạn hết cơ hội playoff, đối thủ còn đua ({opponent_chance})": ["MOTIVATION · Your team is out of the playoffs, the opponent is still in the race ({opponent_chance})", "战意 · 你的球队已无缘季后赛，对手仍在争夺（{opponent_chance}）", "MOTIVACIÓN · Tu equipo está fuera de playoffs, el rival sigue en la pelea ({opponent_chance})", "प्रेरणा · आपकी टीम प्लेऑफ़ से बाहर है, विरोधी अभी दौड़ में है ({opponent_chance})", "동기 · 내 팀은 플레이오프 탈락, 상대는 아직 경쟁 중({opponent_chance})"],
    "ĐỘNG LỰC · Đội bạn gần chắc suất playoff, đối thủ còn đua ({opponent_chance})": ["MOTIVATION · Your team has nearly clinched a playoff spot, the opponent is still in the race ({opponent_chance})", "战意 · 你的球队已锁定季后赛席位，对手仍在争夺（{opponent_chance}）", "MOTIVACIÓN · Tu equipo ya aseguró playoffs, el rival sigue en la pelea ({opponent_chance})", "प्रेरणा · आपकी टीम ने प्लेऑफ़ स्थान पक्का कर लिया है, विरोधी अभी दौड़ में है ({opponent_chance})", "동기 · 내 팀은 플레이오프 확정, 상대는 아직 경쟁 중({opponent_chance})"],
    "ĐỘNG LỰC · Đội bạn còn đua playoff ({mine_chance}), đối thủ gần chắc suất": ["MOTIVATION · Your team is still in the playoff race ({mine_chance}), the opponent has nearly clinched", "战意 · 你的球队仍在争夺季后赛（{mine_chance}），对手已锁定席位", "MOTIVACIÓN · Tu equipo sigue en la pelea por playoffs ({mine_chance}), el rival ya está clasificado", "प्रेरणा · आपकी टीम अभी प्लेऑफ़ दौड़ में है ({mine_chance}), विरोधी का स्थान पक्का है", "동기 · 내 팀은 아직 플레이오프 경쟁 중({mine_chance}), 상대는 진출 확정"],
    "{source} · {away} | {home} · {volume} giao dịch": ["{source} · {away} | {home} · {volume} traded", "{source} · {away} | {home} · 成交 {volume}", "{source} · {away} | {home} · {volume} negociados", "{source} · {away} | {home} · {volume} का कारोबार", "{source} · {away} | {home} · 거래액 {volume}"],
    "Xác suất": ["Win chance", "胜率", "Probabilidad", "जीत की संभावना", "승리 확률"],
    "Giá thị trường = xác suất thắng; số $ là tổng tiền giao dịch kèo thắng": ["Market price = win chance; $ is the total traded on the winner market", "市场价格 = 胜率；$ 为胜负盘总成交额", "Precio de mercado = probabilidad de ganar; $ es el total negociado en el mercado de ganador", "बाज़ार मूल्य = जीत की संभावना; $ विजेता बाज़ार में कुल कारोबार है", "시장 가격 = 승리 확률, $는 승패 시장 총 거래액"],
    "Lần gặp trước": ["Last meeting", "上次交手", "Último enfrentamiento", "पिछला मुकाबला", "지난 맞대결"],
    "CẦU THỦ CHỦ CHỐT · {label}: {detail}": ["KEY PLAYER · {label}: {detail}", "关键球员 · {label}：{detail}", "JUGADOR CLAVE · {label}: {detail}", "मुख्य खिलाड़ी · {label}: {detail}", "핵심 선수 · {label}: {detail}"],
    "CẦU THỦ CHỦ CHỐT · {team}: QB chính {qb}": ["KEY PLAYER · {team}: starting QB {qb}", "关键球员 · {team}：首发 QB {qb}", "JUGADOR CLAVE · {team}: QB titular {qb}", "मुख्य खिलाड़ी · {team}: शुरुआती QB {qb}", "핵심 선수 · {team}: 주전 QB {qb}"],
    "QB chính đội bạn": ["your starting QB", "你方首发 QB", "tu QB titular", "आपका शुरुआती QB", "내 팀 주전 QB"],
    "QB chính đối thủ": ["opponent's starting QB", "对手首发 QB", "QB titular rival", "विरोधी का शुरुआती QB", "상대 주전 QB"],
    "đội bạn": ["your team", "你的球队", "tu equipo", "आपकी टीम", "내 팀"],
    "đối thủ": ["opponent", "对手", "rival", "विरोधी", "상대"],
    "dẫn đầu rushing": ["rushing leader", "冲球领先者", "líder en yardas terrestres", "रशिंग लीडर", "러싱 리더"],
    "dẫn đầu receiving": ["receiving leader", "接球领先者", "líder en recepción", "रिसीविंग लीडर", "리시빙 리더"],
    "dẫn đầu sacks": ["sacks leader", "擒杀领先者", "líder en sacks", "सैक लीडर", "삭 리더"],
    "dẫn đầu tackles": ["tackles leader", "擒抱领先者", "líder en tackles", "टैकल लीडर", "태클 리더"],
    "dẫn đầu ghi điểm": ["scoring leader", "得分领先者", "líder anotador", "स्कोरिंग लीडर", "득점 리더"],
    "dẫn đầu kiến tạo": ["assists leader", "助攻领先者", "líder en asistencias", "असिस्ट लीडर", "어시스트 리더"],
    "dẫn đầu rebound": ["rebounding leader", "篮板领先者", "líder en rebotes", "रिबाउंड लीडर", "리바운드 리더"],
    "Out": ["Out", "缺阵", "Baja", "बाहर", "결장"],
    "Doubtful": ["Doubtful", "大概率缺阵", "Dudoso", "खेलना संदिग्ध", "출전 어려움"],
    "Questionable": ["Questionable", "出战成疑", "Cuestionable", "संदिग्ध", "출전 불투명"],
    "Day-To-Day": ["Day-to-day", "每日观察", "Día a día", "रोज़ाना आकलन", "일일 관찰"],
    "Expert cùng bên bạn: {count} người · {hot} đang lời, {cold} đang lỗ (30 ngày)": ["Experts on your side: {count} · {hot} profitable, {cold} losing (30 days)", "与你同边的专家：{count} 人 · {hot} 人盈利，{cold} 人亏损（30 天）", "Expertos de tu lado: {count} · {hot} con ganancias, {cold} con pérdidas (30 días)", "आपकी साइड के विशेषज्ञ: {count} · {hot} लाभ में, {cold} घाटे में (30 दिन)", "내 쪽 전문가: {count}명 · {hot}명 수익, {cold}명 손실(30일)"],
    "Expert · {a} | {b}": ["Experts · {a} | {b}", "专家 · {a} | {b}", "Expertos · {a} | {b}", "विशेषज्ञ · {a} | {b}", "전문가 · {a} | {b}"],
    "{side}: {count} pick · {units}": ["{side}: {count} picks · {units}", "{side}：{count} 个投注 · {units}", "{side}: {count} picks · {units}", "{side}: {count} पिक्स · {units}", "{side}: {count}개 픽 · {units}"],
    "{side}: {count} pick ({pick_pct}) · {units}": ["{side}: {count} picks ({pick_pct}) · {units}", "{side}：{count} 个投注（{pick_pct}）· {units}", "{side}: {count} picks ({pick_pct}) · {units}", "{side}: {count} पिक्स ({pick_pct}) · {units}", "{side}: {count}개 픽 ({pick_pct}) · {units}"],
    "{units} ({missing} pick thiếu unit)": ["{units} ({missing} picks missing units)", "{units}（{missing} 个投注缺少单位）", "{units} ({missing} picks sin unidades)", "{units} ({missing} पिक्स में यूनिट नहीं)", "{units} ({missing}개 픽의 유닛 누락)"],
    "chưa có unit": ["units unavailable", "暂无单位数据", "unidades no disponibles", "यूनिट उपलब्ध नहीं", "유닛 정보 없음"],
    "Sân trung lập": ["Neutral", "中立场地", "Sede neutral", "तटस्थ मैदान", "중립 경기장"],
    "Kênh phát sóng · {channels}": ["Broadcast · {channels}", "播出频道 · {channels}", "Transmisión · {channels}", "प्रसारण · {channels}", "중계 채널 · {channels}"],
    "Phân tích live": ["Live analysis", "实时分析", "Análisis en vivo", "लाइव विश्लेषण", "실시간 분석"],
    "Mốc phân tích": ["Analysis snapshot", "分析时点", "Momento del análisis", "विश्लेषण का समय", "분석 시점"],
    "Chưa có spread trước trận": ["Pregame spread unavailable", "暂无赛前让分", "Hándicap previo no disponible", "मैच से पहले का स्प्रेड उपलब्ध नहीं है", "경기 전 스프레드 없음"],
    "{team} đang thấp hơn kỳ vọng của spread trước trận ({points} điểm).": ["{team} is {points} points short of the pregame spread.", "{team} 距赛前让分要求差 {points} 分。", "A {team} le faltan {points} puntos para cubrir el hándicap previo.", "{team} मैच से पहले के स्प्रेड से {points} अंक पीछे है।", "{team}의 경기 전 스프레드까지 {points}점 부족합니다."],
    "{team} thua theo spread trước trận ({points} điểm).": ["{team} missed the pregame spread by {points} points.", "{team} 未达到赛前让分，相差 {points} 分。", "{team} no cubrió el hándicap previo por {points} puntos.", "{team} मैच से पहले का स्प्रेड {points} अंकों से चूक गई।", "{team}의 경기 전 스프레드 결과는 {points}점 차이로 패배입니다."],
    "Cách biệt đang đúng bằng spread trước trận.": ["The margin matches the pregame spread.", "分差与赛前让分一致。", "El margen coincide con el hándicap previo.", "अंतर मैच से पहले के स्प्रेड के बराबर है।", "점수 차가 경기 전 스프레드와 같습니다."],
    "Yards chạy": ["Rushing yards", "冲球码数", "Yardas terrestres", "रशिंग यार्ड", "러싱 야드"],
    "Sacks phải chịu": ["Sacks allowed", "被擒杀次数", "Capturas permitidas", "झेले गए सैक", "허용한 색"],
    "Yards ném": ["Passing yards", "传球码数", "Yardas por pase", "पासिंग यार्ड", "패싱 야드"],
    "Ném thành công/thử": ["Completions/attempts", "传球成功/尝试", "Pases completos/intentos", "पूरे पास/प्रयास", "패스 성공/시도"],
    "Lượt chạy": ["Rushing attempts", "冲球次数", "Acarreos", "रशिंग प्रयास", "러싱 시도"],
    "Yards/lượt chạy": ["Yards per rush", "每次冲球码数", "Yardas por acarreo", "प्रति रश यार्ड", "러싱당 야드"],
    "Phạt (lần/yard)": ["Penalties (count/yards)", "犯规（次数/码数）", "Castigos (número/yardas)", "पेनल्टी (संख्या/यार्ड)", "페널티 (횟수/야드)"],
    "+{n} nguồn chưa có số": ["+{n} sources without numbers yet", "+{n} 个来源暂无数据", "+{n} fuentes aún sin datos", "+{n} स्रोतों में अभी आंकड़े नहीं", "+{n}개 출처 아직 수치 없음"],
    "Số liệu mùa · ESPN": ["Season numbers · ESPN", "赛季数据 · ESPN", "Datos de la temporada · ESPN", "सीज़न के आंकड़े · ESPN", "시즌 기록 · ESPN"],
    "Giữ banh": ["Possession time", "控球时间", "Tiempo de posesión", "कब्ज़े का समय", "볼 점유 시간"],
    "Ném phạt thành công/thử": ["Free throws made/attempted", "罚球命中/出手", "Tiros libres anotados/intentados", "फ्री थ्रो सफल/प्रयास", "자유투 성공/시도"],
    "Rebounds tấn công": ["Offensive rebounds", "进攻篮板", "Rebotes ofensivos", "आक्रामक रिबाउंड", "공격 리바운드"],
    "Điểm phản công": ["Fast-break points", "快攻得分", "Puntos de contraataque", "फास्ट ब्रेक अंक", "속공 득점"],
    "Điểm từ mất bóng đối thủ": ["Points off turnovers", "利用失误得分", "Puntos tras pérdidas", "टर्नओवर से अंक", "턴오버 유발 득점"],
    "Phạm lỗi": ["Fouls", "犯规", "Faltas", "फाउल", "파울"],
    "Dẫn nhiều nhất": ["Largest lead", "最大领先", "Mayor ventaja", "सबसे बड़ी बढ़त", "최대 리드"],
    "{team} cần ghi nhiều hơn đối thủ ít nhất {points} điểm trong phần còn lại để cover.": ["{team} must outscore its opponent by at least {points} points the rest of the way to cover.", "{team} 在剩余时间至少要多拿 {points} 分才能赢盘。", "{team} debe anotar al menos {points} puntos más que su rival en lo que queda para cubrir.", "स्प्रेड कवर करने के लिए {team} को शेष समय में प्रतिद्वंद्वी से कम से कम {points} अंक अधिक चाहिए।", "{team}이 스프레드를 커버하려면 남은 시간에 상대보다 최소 {points}점 더 내야 합니다."],
    "{team} đã ghi TD sau các drive dài {distances} yard.": ["{team} scored touchdowns on drives of {distances} yards.", "{team} 在推进 {distances} 码后取得达阵。", "{team} anotó touchdowns en series de {distances} yardas.", "{team} ने {distances} यार्ड की ड्राइवों पर टचडाउन किए।", "{team}은 {distances}야드 드라이브에서 터치다운을 기록했습니다."],
    "{team} chuyển đổi third down {own}, thấp hơn {other} của đối thủ, nên khó kéo dài drive.": ["{team} converted {own} on third down against its opponent’s {other}, making drives harder to sustain.", "{team} 的三档转换为 {own}，低于对手的 {other}，进攻因此难以延续。", "{team} convirtió {own} en tercer intento frente al {other} del rival, lo que dificultó sostener sus series.", "{team} का थर्ड डाउन {own} रहा, जबकि प्रतिद्वंद्वी का {other}, जिससे ड्राइव जारी रखना मुश्किल हुआ।", "{team}의 서드 다운 성공은 {own}으로 상대의 {other}보다 낮아 공격을 이어가기 어려웠습니다."],
    "QB của {team} đã bị sack {count} lần, làm các drive khó duy trì hơn.": ["The {team} quarterback has taken {count} sacks, making drives harder to sustain.", "{team} 的四分卫被擒杀 {count} 次，进攻更难延续。", "El quarterback de {team} recibió {count} capturas, lo que dificultó sostener sus series.", "{team} के क्वार्टरबैक को {count} बार सैक किया गया, जिससे ड्राइव जारी रखना मुश्किल हुआ।", "{team} 쿼터백은 {count}회 색을 허용해 공격을 이어가기 어려웠습니다."],
    "{team} mất bóng {count} lần, nhiều hơn đối thủ.": ["{team} turned the ball over {count} times, more than its opponent.", "{team} 失误丢球 {count} 次，多于对手。", "{team} perdió el balón {count} veces, más que su rival.", "{team} ने {count} बार गेंद गंवाई, जो प्रतिद्वंद्वी से अधिक है।", "{team}은 상대보다 많은 {count}번의 턴오버를 기록했습니다."],
    "{team} đã rút cách biệt từ {before} xuống {now} điểm.": ["{team} cut the deficit from {before} points to {now}.", "{team} 将分差从 {before} 分缩小到 {now} 分。", "{team} redujo la desventaja de {before} a {now} puntos.", "{team} ने अंतर {before} से घटाकर {now} अंक कर दिया।", "{team}은 점수 차를 {before}점에서 {now}점으로 줄였습니다."],
    "Từ mốc trước, {team} ghi nhiều hơn đối thủ {points} điểm.": ["Since the last snapshot, {team} has outscored its opponent by {points} points.", "自上一时点，{team} 比对手多得 {points} 分。", "Desde el análisis anterior, {team} anotó {points} puntos más que su rival.", "पिछले विश्लेषण से {team} ने प्रतिद्वंद्वी से {points} अंक अधिक बनाए।", "이전 분석 이후 {team}은 상대보다 {points}점 더 기록했습니다."],
    "{team} vẫn tạo được {own} yard mỗi play, đối thủ đạt {other}.": ["{team} is still gaining {own} yards per play, against {other} for its opponent.", "{team} 仍能每档推进 {own} 码，对手为 {other} 码。", "{team} aún promedia {own} yardas por jugada frente a {other} del rival.", "{team} अभी भी प्रति प्ले {own} यार्ड बना रही है, जबकि प्रतिद्वंद्वी के {other} हैं।", "{team}은 여전히 플레이당 {own}야드를 얻고 있으며 상대는 {other}야드입니다."],
    "{team} đã có drive ghi TD dài {distance} yard để làm cơ sở kéo lại thế trận.": ["{team} has already put together a {distance}-yard touchdown drive, a route back into the game.", "{team} 已完成一次 {distance} 码达阵进攻，仍有追赶机会。", "{team} ya completó una serie de {distance} yardas con touchdown, una vía para volver al partido.", "{team} ने पहले ही {distance} यार्ड की टचडाउन ड्राइव की है, जो वापसी की राह दिखाती है।", "{team}은 이미 {distance}야드 터치다운 드라이브를 만들어 추격 가능성을 보였습니다."],
    "Trong hai drive tới, xem {team} có bảo vệ QB tốt hơn và chuyển đổi được third down hay không.": ["Over the next two drives, see whether {team} protects its quarterback and converts third downs.", "接下来两轮进攻，关注 {team} 能否更好地保护四分卫并完成三档转换。", "En las próximas dos series, fíjate si {team} protege a su quarterback y convierte terceros intentos.", "अगली दो ड्राइव में देखें कि {team} अपने क्वार्टरबैक को बचा पाती है और थर्ड डाउन बदल पाती है या नहीं।", "다음 두 드라이브에서 {team}이 쿼터백을 보호하고 서드 다운을 성공하는지 보세요."],
    "Trong hai drive tới, xem {team} có hạn chế được đường chạy và buộc đối thủ gặp third down dài hay không.": ["Over the next two drives, watch whether {team} slows the run and forces third-and-long.", "接下来两轮进攻，关注 {team} 能否限制跑球并迫使对手面对三档长码数。", "En las próximas dos series, observa si {team} frena la carrera y fuerza terceros intentos largos.", "अगली दो ड्राइव में देखें कि {team} रन रोककर प्रतिद्वंद्वी को थर्ड-एंड-लॉन्ग में डाल पाती है या नहीं।", "다음 두 드라이브에서 {team}이 러싱을 막고 상대를 서드 앤 롱으로 몰아넣는지 보세요."],
    "Các drive đó có cú chạy TD dài {distances} yard.": ["Those drives included touchdown runs of {distances} yards.", "这些进攻包含 {distances} 码的冲球达阵。", "Esas series incluyeron carreras de touchdown de {distances} yardas.", "उन ड्राइवों में {distances} यार्ड के रशिंग टचडाउन शामिल थे।", "해당 드라이브에는 {distances}야드 러싱 터치다운이 포함됐습니다."],
    "{player} chuyền thành công {passing}, nhưng đã bị sack {count} lần.": ["{player} completed {passing} passes and took {count} sacks.", "{player} 传球完成 {passing}，被擒杀 {count} 次。", "{player} completó {passing} pases y recibió {count} capturas.", "{player} ने {passing} पास पूरे किए और {count} बार सैक हुए।", "{player}은 패스 {passing}을 성공했고 색을 {count}회 허용했습니다."],
    "{team} ném rổ đạt {own}%, trong khi đối thủ đạt {other}%.": ["{team} shot {own}% from the field against {other}% for its opponent.", "{team} 投篮命中率为 {own}%，对手为 {other}%。", "{team} acertó el {own}% de sus tiros de campo frente al {other}% de su rival.", "{team} की फील्ड गोल दर {own}% रही, प्रतिद्वंद्वी की {other}%।", "{team}의 야투율은 {own}%, 상대의 야투율은 {other}%입니다."],
    "{team} dẫn rebound {own}–{other}, giúp kiểm soát bóng bật bảng tốt hơn.": ["{team} leads {own}–{other} in rebounds, controlling the boards.", "{team} 以 {own}–{other} 领先篮板。", "{team} lidera {own}–{other} en rebotes y controla los tableros.", "{team} रिबाउंड में {own}–{other} से आगे है।", "{team}은 리바운드에서 {own}–{other}으로 앞섭니다."],
    "Trong vài lượt bóng tới, xem đội đang dưới kỳ vọng có giảm mất bóng và cải thiện chất lượng cú ném hay không.": ["Over the next few possessions, watch whether the underperforming team cuts turnovers and gets better shots.", "接下来关注落后于预期的一方能否减少失误并改善出手机会。", "En las próximas posesiones, mira si el equipo que rinde por debajo de lo esperado pierde menos balones y consigue mejores tiros.", "अगले पज़ेशन में देखें कि उम्मीद से पीछे की टीम टर्नओवर घटाकर बेहतर शॉट ले पाती है या नहीं।", "다음 공격에서 기대에 못 미치는 팀이 턴오버를 줄이고 더 좋은 슛을 만드는지 보세요."],
    "Đang chờ ESPN cập nhật box score.": ["Waiting for ESPN to update the box score.", "等待 ESPN 更新技术统计。", "Esperando que ESPN actualice las estadísticas.", "ESPN के बॉक्स स्कोर अपडेट की प्रतीक्षा है।", "ESPN 박스스코어 업데이트를 기다리는 중입니다."],
    "Chưa tải được lịch sử phân tích.": ["The analysis history could not be loaded.", "无法加载分析历史。", "No se pudo cargar el historial del análisis.", "विश्लेषण इतिहास लोड नहीं हो सका।", "분석 기록을 불러오지 못했습니다."],
    "Tỷ số riêng ở {quarter} là {points}.": ["The score within {quarter} was {points}.", "{quarter} 的单节比分是 {points}。", "El parcial de {quarter} fue {points}.", "{quarter} का स्कोर {points} रहा।", "{quarter}의 쿼터 점수는 {points}입니다."],
    "{player} chạy {yards} yard ghi TD.": ["{player} ran {yards} yards for a touchdown.", "{player} 冲球 {yards} 码达阵。", "{player} corrió {yards} yardas para un touchdown.", "{player} ने {yards} यार्ड दौड़कर टचडाउन किया।", "{player}이 {yards}야드 러싱 터치다운을 기록했습니다."],
    "{player} góp mặt trong pha chuyền TD {yards} yard.": ["{player} was involved in a {yards}-yard touchdown pass.", "{player} 参与了 {yards} 码传球达阵。", "{player} participó en un pase de touchdown de {yards} yardas.", "{player} {yards} यार्ड के टचडाउन पास में शामिल थे।", "{player}이 {yards}야드 패스 터치다운에 관여했습니다."],
    "{player} đá field goal {yards} yard thành công.": ["{player} made a {yards}-yard field goal.", "{player} 命中了 {yards} 码任意球。", "{player} acertó un gol de campo de {yards} yardas.", "{player} ने {yards} यार्ड का फील्ड गोल किया।", "{player}이 {yards}야드 필드골을 성공했습니다."],
    "{player} bắt đường chuyền TD {yards} yard từ {passer}.": ["{player} caught a {yards}-yard touchdown pass from {passer}.", "{player} 接住了 {passer} 的 {yards} 码达阵传球。", "{player} atrapó un pase de touchdown de {yards} yardas de {passer}.", "{player} ने {passer} का {yards} यार्ड का टचडाउन पास पकड़ा।", "{player}이 {passer}의 {yards}야드 터치다운 패스를 받았습니다."],
    "{team} tiến được {yards} yard rồi bỏ lỡ cơ hội ghi điểm vì đá hỏng field goal.": ["{team} drove {yards} yards but missed the field goal.", "{team} 推进 {yards} 码后错失任意球。", "{team} avanzó {yards} yardas pero falló el gol de campo.", "{team} ने {yards} यार्ड आगे बढ़कर फील्ड गोल गंवाया।", "{team}은 {yards}야드를 전진한 뒤 필드골을 놓쳤습니다."],
    "{team} bỏ lỡ cơ hội ghi điểm vì đá hỏng field goal.": ["{team} lost a scoring opportunity with a missed field goal.", "{team} 错失了任意球得分机会。", "{team} desaprovechó una ocasión al fallar el gol de campo.", "{team} ने फील्ड गोल चूककर स्कोर का मौका गंवाया।", "{team}은 필드골 실패로 득점 기회를 놓쳤습니다."],
    "{team} mất bóng trong giai đoạn này.": ["{team} turned the ball over during this stretch.", "{team} 在这段时间失误丢球。", "{team} perdió el balón durante este tramo.", "{team} ने इस दौरान गेंद गंवाई।", "{team}은 이 구간에서 턴오버를 기록했습니다."],
    "Đây là giai đoạn {team} vượt lên sau khi bị dẫn.": ["This was when {team} went ahead after trailing.", "{team} 在这一阶段从落后转为领先。", "En este tramo, {team} pasó de ir perdiendo a ponerse por delante.", "इसी दौरान पिछड़ रही {team} ने बढ़त ली।", "이 구간에서 뒤지던 {team}이 역전에 성공했습니다."],
    "{team} có chuỗi ghi {points} điểm liên tiếp mà đối thủ không đáp lại.": ["{team} went on an unanswered {points}-point run.", "{team} 打出一波 {points} 比 0 的攻势。", "{team} encadenó {points} puntos sin respuesta.", "{team} ने बिना जवाब के लगातार {points} अंक बनाए।", "{team}은 상대 득점 없이 연속 {points}점을 올렸습니다."],
    "{team} kết thúc trận với cách biệt {points} điểm trước {other}.": ["{team} finished {points} points ahead of {other}.", "{team} 最终领先 {other} {points} 分。", "{team} terminó {points} puntos por delante de {other}.", "{team} ने {other} को {points} अंक से हराया।", "{team}이 {other}에 {points}점 앞서 경기를 마쳤습니다."],
    "{team} đang dẫn {other} {points} điểm trên bảng tỷ số.": ["{team} leads {other} by {points} points.", "{team} 领先 {other} {points} 分。", "{team} aventaja a {other} por {points} puntos.", "{team}, {other} से {points} अंक आगे है।", "{team}이 {other}에 {points}점 앞서고 있습니다."],
    "Nhìn vào thế trận, {team} tạo được {own} yard so với {other} của đối thủ.": ["{team} has gained {own} yards against {other} for its opponent.", "{team} 推进了 {own} 码，对手为 {other} 码。", "{team} consiguió {own} yardas frente a {other} de su rival.", "{team} ने {own} यार्ड बनाए, प्रतिद्वंद्वी ने {other}।", "{team}은 {own}야드를 얻었고 상대는 {other}야드입니다."],
    "{team} cũng có lợi thế ở vạch ba điểm, ném vào {own} quả so với {other} của đối thủ.": ["{team} also has an edge from three, with {own} makes against {other} for its opponent.", "{team} 三分命中 {own} 球，对手为 {other} 球。", "{team} también domina desde el triple con {own} aciertos frente a {other} del rival.", "{team} ने {own} थ्री-पॉइंटर लगाए, प्रतिद्वंद्वी के {other} रहे।", "{team}은 3점슛을 {own}개 성공했고 상대는 {other}개입니다."],
    "Nếu {team} duy trì được drive qua những lần third down đó, họ mới tạo thêm cơ hội thu hẹp cách biệt.": ["Extending those drives on third down would give {team} more opportunities to close the gap.", "如果 {team} 能在三档延续进攻，就有更多机会缩小分差。", "Prolongar esas series en tercer intento le daría a {team} más oportunidades para recortar la diferencia.", "थर्ड डाउन पर ड्राइव जारी रखने से {team} को अंतर घटाने के अधिक मौके मिलेंगे।", "서드 다운에서 공격을 이어가면 {team}에 점수 차를 줄일 기회가 더 생깁니다."],
    "Thống kê trận": ["Game statistics", "比赛数据", "Estadísticas del partido", "मैच के आँकड़े", "경기 통계"],
    "So sánh third down và hiệu quả chạy bóng ở hai drive tiếp theo.": ["Compare third-down conversions and rushing over the next two drives.", "比较接下来两轮进攻的三档转换和冲球表现。", "Compara los terceros intentos y el juego terrestre en las próximas dos series.", "अगली दो ड्राइव में थर्ड डाउन और रशिंग की तुलना करें।", "다음 두 드라이브의 서드 다운과 러싱을 비교하세요."],
    "So sánh cầu thủ · ESPN top 10 theo chỉ số": ["Player comparison · ESPN top 10 by statistic", "球员对比 · ESPN 单项前十", "Comparación de jugadores · top 10 de ESPN por estadística", "खिलाड़ी तुलना · आँकड़े के अनुसार ESPN शीर्ष 10", "선수 비교 · ESPN 기록별 상위 10명"],
    "Mùa {season} · cập nhật {updated}": ["Season {season} · updated {updated}", "{season} 赛季 · 更新 {updated}", "Temporada {season} · actualizado {updated}", "सीज़न {season} · अपडेट {updated}", "{season} 시즌 · 업데이트 {updated}"],
    "{team} · bên pick": ["{team} · pick side", "{team} · 选中方", "{team} · lado elegido", "{team} · चुना पक्ष", "{team} · 선택한 팀"],
    "Không có dữ liệu top 10": ["No top-10 data", "暂无前十数据", "Sin datos del top 10", "शीर्ष 10 का डेटा नहीं", "상위 10 데이터 없음"],
    "Chỉ so sánh top 10 ESPN theo từng chỉ số; không xác nhận cầu thủ ra sân hay lợi thế kèo.": ["ESPN top 10 by statistic only; player availability and betting advantage are not confirmed.", "仅对比 ESPN 单项前十；不确认球员出场或投注优势。", "Solo top 10 de ESPN por estadística; no confirma disponibilidad ni ventaja de apuesta.", "केवल आँकड़े के अनुसार ESPN शीर्ष 10; खिलाड़ी की उपलब्धता या दांव का लाभ पक्का नहीं।", "ESPN 기록별 상위 10명만 비교하며 출전 여부나 베팅 우위는 확인되지 않습니다."],
    "Interceptions phòng ngự": ["Defensive interceptions", "防守抄截", "Intercepciones defensivas", "डिफेंसिव इंटरसेप्शन", "수비 인터셉트"],
    "ESPN · Top 10 toàn giải theo chỉ số: {players}": ["ESPN · League-wide top 10 by statistic: {players}", "ESPN · 全联盟单项前十：{players}", "ESPN · Top 10 de la liga por estadística: {players}", "ESPN · लीग में आँकड़े के अनुसार शीर्ष 10: {players}", "ESPN · 리그 전체 기록별 상위 10명: {players}"],
    "{team} · {player} · #{rank} {category}: {value} · mùa {season} · cập nhật {updated}": ["{team} · {player} · #{rank} {category}: {value} · season {season} · updated {updated}", "{team} · {player} · {category}第 {rank} 名：{value} · {season} 赛季 · 更新 {updated}", "{team} · {player} · #{rank} {category}: {value} · temporada {season} · actualizado {updated}", "{team} · {player} · #{rank} {category}: {value} · सीज़न {season} · अपडेट {updated}", "{team} · {player} · {category} #{rank}: {value} · {season} 시즌 · 업데이트 {updated}"],
    "Không rõ thời gian cập nhật": ["update time unavailable", "更新时间未知", "hora de actualización desconocida", "अपडेट समय अज्ञात", "업데이트 시간 미상"],
    "Xếp hạng đội · {teams}": ["Team rankings · {teams}", "球队排名 · {teams}", "Clasificación de equipos · {teams}", "टीम रैंकिंग · {teams}", "팀 순위 · {teams}"],
    "{team} · {rank_type} {rank}{record}{published} · đã tải lúc {updated}{stale}": ["{team} · {rank_type} {rank}{record}{published} · retrieved {updated}{stale}", "{team} · {rank_type} {rank}{record}{published} · 获取于 {updated}{stale}", "{team} · {rank_type} {rank}{record}{published} · consultado {updated}{stale}", "{team} · {rank_type} {rank}{record}{published} · प्राप्त {updated}{stale}", "{team} · {rank_type} {rank}{record}{published} · 수집 {updated}{stale}"],
    " · dữ liệu cũ": [" · stale data", " · 数据已过时", " · datos desactualizados", " · पुराना डेटा", " · 오래된 데이터"],
    " · công bố {published}": [" · published {published}", " · 发布于 {published}", " · publicado {published}", " · प्रकाशित {published}", " · 발표 {published}"],
    "Hạt giống {conference}": ["{conference} seed", "{conference} 种子", "Cabeza de serie {conference}", "{conference} सीड", "{conference} 시드"],
    "Xếp hạng": ["Ranking", "排名", "Clasificación", "रैंकिंग", "순위"],
    "chưa có hạng": ["rank unavailable", "排名暂无", "clasificación no disponible", "रैंक उपलब्ध नहीं", "순위 정보 없음"],
    "Passing yards": ["Passing yards", "传球码数", "Yardas de pase", "पासिंग यार्ड", "패싱 야드"],
    "Passing TD": ["Passing TD", "传球达阵", "TD de pase", "पासिंग TD", "패싱 터치다운"],
    "Rushing yards": ["Rushing yards", "冲球码数", "Yardas de carrera", "रशिंग यार्ड", "러싱 야드"],
    "Rushing TD": ["Rushing TD", "冲球达阵", "TD de carrera", "रशिंग TD", "러싱 터치다운"],
    "Receiving yards": ["Receiving yards", "接球码数", "Yardas de recepción", "रिसीविंग यार्ड", "리시빙 야드"],
    "Receiving TD": ["Receiving TD", "接球达阵", "TD de recepción", "रिसीविंग TD", "리시빙 터치다운"],
    "Tackles": ["Tackles", "擒抱", "Tacleadas", "टैकल", "태클"],
    "Sacks": ["Sacks", "擒杀", "Sacks", "सैक", "색"],
    "Interceptions": ["Interceptions", "抄截", "Intercepciones", "इंटरसेप्शन", "인터셉션"],
    "Points mỗi trận": ["Points per game", "场均得分", "Puntos por partido", "प्रति मैच अंक", "경기당 득점"],
    "Assists mỗi trận": ["Assists per game", "场均助攻", "Asistencias por partido", "प्रति मैच असिस्ट", "경기당 어시스트"],
    "Rebounds mỗi trận": ["Rebounds per game", "场均篮板", "Rebotes por partido", "प्रति मैच रिबाउंड", "경기당 리바운드"],
    "Steals mỗi trận": ["Steals per game", "场均抢断", "Robos por partido", "प्रति मैच स्टील", "경기당 스틸"],
    "Blocks mỗi trận": ["Blocks per game", "场均盖帽", "Tapones por partido", "प्रति मैच ब्लॉक", "경기당 블록"],
    "3 điểm thành công mỗi trận": ["3-pointers made per game", "场均三分命中", "Triples anotados por partido", "प्रति मैच सफल थ्री-पॉइंटर", "경기당 성공 3점슛"],
    "{label}: vé {tickets} · tiền {money}": ["{label}: tickets {tickets} · money {money}", "{label}：投注单 {tickets} · 资金 {money}", "{label}: boletos {tickets} · dinero {money}", "{label}: टिकट {tickets} · पैसा {money}", "{label}: 베팅 수 {tickets} · 금액 {money}"],
    "Tiền lớn nghiêng về bạn": ["Big money leans your way", "大额资金偏向你这边", "El dinero fuerte se inclina a tu lado", "बड़ा पैसा आपकी ओर", "큰돈이 내 쪽으로 기움"],
    "Tiền lớn ở bên kia": ["Big money is on the other side", "大额资金在另一边", "El dinero fuerte está del otro lado", "बड़ा पैसा दूसरी साइड पर", "큰돈은 반대편"],
    "Public": ["Public", "公众", "Público", "पब्लिक", "대중"],
    "TREND RADAR · {group} {record} · ROI {roi}{prior}{change}{freshness} · {verdict}": ["TREND RADAR · {group} {record} · ROI {roi}{prior}{change}{freshness} · {verdict}", "趋势雷达 · {group} {record} · ROI {roi}{prior}{change}{freshness} · {verdict}", "RADAR DE TENDENCIA · {group} {record} · ROI {roi}{prior}{change}{freshness} · {verdict}", "ट्रेंड रडार · {group} {record} · ROI {roi}{prior}{change}{freshness} · {verdict}", "트렌드 레이더 · {group} {record} · ROI {roi}{prior}{change}{freshness} · {verdict}"],
    " · 7 ngày trước ROI {roi}": [" · previous 7 days ROI {roi}", " · 前 7 天 ROI {roi}", " · ROI de los 7 días anteriores {roi}", " · पिछले 7 दिन ROI {roi}", " · 이전 7일 ROI {roi}"],
    " · đổi {delta} điểm ROI": [" · change {delta} ROI points", " · ROI 变化 {delta} 个百分点", " · cambio de {delta} puntos de ROI", " · ROI में {delta} अंक बदलाव", " · ROI {delta}%p 변화"],
    " · đến {date}": [" · through {date}", " · 截至 {date}", " · hasta {date}", " · {date} तक", " · {date}까지"],
    "đang tăng và có lời → hỗ trợ pick": ["rising and profitable → supports the pick", "上升且盈利 → 支持该投注", "sube y es rentable → apoya la jugada", "बढ़ता और लाभदायक → पिक का समर्थन", "상승 및 수익 중 → 픽 지지"],
    "đang giảm và đang lỗ → cảnh báo": ["falling and losing → warning", "下降且亏损 → 警告", "baja y pierde → alerta", "गिरता और घाटे में → चेतावनी", "하락 및 손실 중 → 경고"],
    "tín hiệu mới, chưa có 7 ngày trước để so": ["new signal; no prior 7-day period to compare", "新信号；无前 7 天可比", "señal nueva; no hay 7 días previos para comparar", "नया संकेत; तुलना के लिए पिछले 7 दिन नहीं", "신규 신호, 비교할 이전 7일 없음"],
    "đang hồi phục nhưng ROI vẫn chưa dương": ["recovering, but ROI is still not positive", "正在恢复，但 ROI 仍未转正", "se recupera, pero el ROI aún no es positivo", "सुधार हो रहा है, पर ROI अभी सकारात्मक नहीं", "회복 중이지만 ROI는 아직 양수가 아님"],
    "đang chậm lại nhưng ROI hiện tại vẫn còn dương": ["slowing, but current ROI remains positive", "动能放缓，但当前 ROI 仍为正", "se desacelera, pero el ROI actual sigue positivo", "धीमा पड़ रहा है, पर मौजूदा ROI सकारात्मक है", "둔화 중이지만 현재 ROI는 양수"],
    "chưa thay đổi rõ": ["no clear change", "暂无明显变化", "sin cambio claro", "कोई स्पष्ट बदलाव नहीं", "뚜렷한 변화 없음"],
    "Tin tức trước trận": ["Pregame news", "赛前新闻", "Noticias previas", "प्रीगेम खबरें", "경기 전 뉴스"],
    "Playoff trước trận": ["Pregame playoff context", "赛前季后赛背景", "Contexto de playoffs previo", "प्रीगेम प्लेऑफ़ संदर्भ", "경기 전 플레이오프 상황"],
    "Thời tiết giờ đá": ["Weather at kickoff", "开赛时天气", "Clima al inicio", "किकऑफ़ का मौसम", "경기 시작 날씨"],
    "Pregame → kết quả": ["Pregame → result", "赛前 → 结果", "Previo → resultado", "प्रीगेम → नतीजा", "경기 전 → 결과"],
    "Spread 0 kèo": ["Spread · 0 picks", "让分 · 0 个投注", "Spread · 0 jugadas", "स्प्रेड · 0 पिक्स", "스프레드 · 0픽"],
    "{count} kèo chỉ có consensus — bỏ qua": ["{count} consensus-only picks — skip", "{count} 个仅有共识的投注 — 跳过", "{count} jugadas solo por consenso — omitir", "{count} केवल सहमति वाले पिक्स — छोड़ें", "컨센서스만 있는 {count}픽 — 건너뛰기"],
    "{wins} thắng · {losses} thua": ["{wins} wins · {losses} losses", "{wins} 胜 · {losses} 负", "{wins} ganadas · {losses} perdidas", "{wins} जीत · {losses} हार", "{wins}승 · {losses}패"],
    "{games} trận · {wins} thắng · {losses} thua": ["{games} games · {wins} wins · {losses} losses", "{games} 场 · {wins} 胜 · {losses} 负", "{games} partidos · {wins} ganadas · {losses} perdidas", "{games} मैच · {wins} जीत · {losses} हार", "{games}경기 · {wins}승 · {losses}패"],
    "Kết quả hôm nay · {count} trận": ["Today's results · {count} games", "今日结果 · {count} 场", "Resultados de hoy · {count} partidos", "आज के नतीजे · {count} मैच", "오늘 결과 · {count}경기"],
    "{count} kèo đã chấm · {wins} thắng – {losses} thua – {pushes} hòa": ["{count} graded picks · {wins} wins – {losses} losses – {pushes} pushes", "{count} 个已结算投注 · {wins} 胜 – {losses} 负 – {pushes} 走盘", "{count} jugadas calificadas · {wins} ganadas – {losses} perdidas – {pushes} nulas", "{count} ग्रेडेड पिक्स · {wins} जीत – {losses} हार – {pushes} पुश", "채점 {count}픽 · {wins}승 – {losses}패 – {pushes}푸시"],
    "Bên 1": ["Side 1", "第一方", "Lado 1", "साइड 1", "1번 사이드"],
    "Bên 2": ["Side 2", "第二方", "Lado 2", "साइड 2", "2번 사이드"],
    "{count} kèo expert": ["{count} expert picks", "{count} 个专家投注", "{count} jugadas de expertos", "{count} विशेषज्ञ पिक्स", "전문가 픽 {count}개"],
    "Cùng giải · market · tỷ lệ picks": ["Same league · market · pick rate", "同联赛 · 市场 · 投注比例", "Misma liga · mercado · porcentaje", "समान लीग · मार्केट · पिक दर", "같은 리그 · 마켓 · 픽 비율"],
    "Lịch sử prime cùng tỷ lệ": ["Prime-game history at the same rate", "相同比例的焦点赛历史", "Historial prime con el mismo porcentaje", "समान दर का प्राइम-गेम इतिहास", "동일 비율 프라임 경기 기록"],
    "Đổi lúc": ["Changed at", "变动时间", "Cambió a las", "बदलने का समय", "변경 시각"],
    "Mới có {count} kèo, chưa đủ mẫu": ["Only {count} picks; sample is too small", "仅 {count} 个投注；样本不足", "Solo hay {count} jugadas; la muestra es insuficiente", "केवल {count} पिक्स; नमूना छोटा है", "{count}픽뿐이라 표본 부족"],
    "Cả theo và ngược đều chưa có lời": ["Neither following nor fading is profitable yet", "跟随和反向目前都未盈利", "Ni seguir ni ir en contra es rentable aún", "फ़ॉलो और फ़ेड दोनों अभी लाभ में नहीं हैं", "따르기와 반대 모두 아직 수익 없음"],
    "Dễ dùng nhất: {pct}% expert cùng phía → {action}": ["Easiest rule: {pct}% of experts on one side → {action}", "最易用：{pct}% 专家同边 → {action}", "Regla más sencilla: {pct}% de expertos del mismo lado → {action}", "सबसे आसान नियम: {pct}% विशेषज्ञ एक साइड → {action}", "가장 쉬운 규칙: 전문가 {pct}% 같은 쪽 → {action}"],
    "Chưa có nhóm nào đủ dữ liệu và có lời": ["No group has enough data and a profit yet", "暂无同时具备足够数据和盈利的组别", "Ningún grupo tiene aún suficientes datos y beneficio", "अभी किसी समूह के पास पर्याप्त डेटा और लाभ नहीं है", "충분한 데이터와 수익이 있는 그룹 없음"],
    "Không nên dùng Consensus làm tín hiệu riêng lúc này.": ["Do not use consensus as a standalone signal yet.", "目前不应把共识作为独立信号。", "No conviene usar el consenso como señal única todavía.", "अभी सहमति को अकेले संकेत के रूप में न लें।", "지금은 컨센서스를 단독 신호로 쓰지 마세요."],
    "Đồng thuận": ["Consensus", "共识", "Consenso", "सहमति", "컨센서스"],
    "% expert cùng phía": ["% experts on the same side", "同边专家占比", "% de expertos del mismo lado", "एक साइड के विशेषज्ञ %", "같은 쪽 전문가 %"],
    "Số kèo": ["Pick count", "投注数", "Número de jugadas", "पिक संख्या", "픽 수"],
    "ROI ngược": ["Fade ROI", "反向 ROI", "ROI al ir en contra", "फ़ेड ROI", "반대 ROI"],
    "hòa vốn 52,4%": ["52.4% break-even", "52.4% 盈亏平衡", "52,4 % de equilibrio", "52.4% ब्रेक-ईवन", "손익분기 52.4%"],
    "Chuỗi": ["Streaks", "连续走势", "Rachas", "स्ट्रीक", "연속 기록"],
    "chưa có pick": ["no picks yet", "暂无投注", "aún no hay jugadas", "अभी कोई पिक नहीं", "아직 픽 없음"],
    "Chưa đủ 30 pick để kết luận.": ["Fewer than 30 picks; no conclusion yet.", "不足 30 个投注，暂不下结论。", "Menos de 30 jugadas; aún no hay conclusión.", "30 से कम पिक्स; अभी निष्कर्ष नहीं।", "30픽 미만이라 아직 결론 없음."],
    "Tín hiệu lịch sử rõ": ["Clear historical signal", "明确的历史信号", "Señal histórica clara", "स्पष्ट ऐतिहासिक संकेत", "뚜렷한 과거 신호"],
    "Có lợi, nhưng chưa chắc": ["Promising, but uncertain", "有利，但仍不确定", "Favorable, pero incierto", "लाभदायक, पर अनिश्चित", "유리하지만 불확실"],
    "Chưa thấy lợi thế": ["No edge found yet", "尚未发现优势", "Aún no se observa ventaja", "अभी कोई बढ़त नहीं", "아직 우위 없음"],
    "{label}: thắng {rate}": ["{label}: {rate} win rate", "{label}：胜率 {rate}", "{label}: tasa de victorias {rate}", "{label}: जीत दर {rate}", "{label}: 승률 {rate}"],
    "{wins} thắng · {losses} thua trong {count} pick tương tự.": ["{wins} wins · {losses} losses in {count} similar picks.", "{count} 个类似投注中 {wins} 胜 · {losses} 负。", "{wins} ganadas · {losses} perdidas en {count} jugadas similares.", "{count} समान पिक्स में {wins} जीत · {losses} हार।", "유사 {count}픽에서 {wins}승 · {losses}패."],
    "{wins} thắng · {losses} thua · {pushes} hòa trong {count} pick tương tự.": ["{wins} wins · {losses} losses · {pushes} pushes in {count} similar picks.", "{count} 个类似投注中 {wins} 胜 · {losses} 负 · {pushes} 走盘。", "{wins} ganadas · {losses} perdidas · {pushes} nulas en {count} jugadas similares.", "{count} समान पिक्स में {wins} जीत · {losses} हार · {pushes} पुश।", "유사 {count}픽에서 {wins}승 · {losses}패 · {pushes}푸시."],
    "CI 95% (tất cả)": ["95% CI (all)", "95% 置信区间（全部）", "IC 95 % (todos)", "95% CI (सभी)", "95% CI(전체)"],
    "ROI (tất cả)": ["ROI (all)", "ROI（全部）", "ROI (todos)", "ROI (सभी)", "ROI(전체)"],
    "Tốt hơn line đóng cửa {better} lần, bằng {same}, tệ hơn {worse} (spread và total, pick trước trận, cách line đóng dưới 6 điểm)": ["Beat the closing line {better} times, matched {same}, worse {worse} (spread and total, pregame picks within 6 points of the close)", "优于收盘盘口 {better} 次、持平 {same} 次、较差 {worse} 次（让分与总分，赛前投注，距收盘不足 6 分）", "Mejor que el cierre {better} veces, igual {same}, peor {worse} (spread y total, jugadas prepartido a menos de 6 puntos del cierre)", "क्लोज़िंग लाइन से बेहतर {better} बार, बराबर {same}, खराब {worse} (स्प्रेड/टोटल, मैच से पहले के पिक, क्लोज़ से 6 अंक के भीतर)", "클로징 라인보다 우수 {better}회, 동일 {same}, 열세 {worse}(스프레드/토탈, 경기 전 픽, 마감 대비 6포인트 미만)"],
    "Phong độ AN (30 ngày)": ["AN form (30 days)", "AN 状态（30 天）", "Forma AN (30 días)", "AN फ़ॉर्म (30 दिन)", "AN 흐름(30일)"],
    "Chưa có hai giai đoạn để so sánh.": ["Not enough periods to compare.", "没有足够的时期可比较。", "No hay dos periodos para comparar.", "तुलना के लिए दो अवधियाँ नहीं हैं।", "비교할 두 기간이 없습니다."],
    "↗ Tăng": ["↗ Rising", "↗ 上升", "↗ Sube", "↗ बढ़ रहा", "↗ 상승"],
    "↘ Giảm": ["↘ Falling", "↘ 下降", "↘ Baja", "↘ गिर रहा", "↘ 하락"],
    "→ Ngang": ["→ Flat", "→ 持平", "→ Estable", "→ सपाट", "→ 보합"],
    "● Mới": ["● New", "● 新增", "● Nuevo", "● नया", "● 신규"],
    "○ Hết": ["○ Gone", "○ 消失", "○ Desapareció", "○ समाप्त", "○ 종료"],
    "7 ngày trước": ["Previous 7 days", "前 7 天", "7 días anteriores", "पिछले 7 दिन", "이전 7일"],
    "Cách": ["Method", "方法", "Método", "तरीका", "방식"],
    "đỉnh → đáy": ["peak → trough", "峰值 → 谷值", "pico → mínimo", "शिखर → निचला स्तर", "고점 → 저점"],
    "Chuỗi hiện tại": ["Current streak", "当前连续走势", "Racha actual", "मौजूदा स्ट्रीक", "현재 연속 기록"],
    "tốt nhất {best} · tệ nhất {worst}": ["best {best} · worst {worst}", "最佳 {best} · 最差 {worst}", "mejor {best} · peor {worst}", "सर्वश्रेष्ठ {best} · सबसे खराब {worst}", "최고 {best} · 최저 {worst}"],
    "Giữ dấu −": ["Stayed negative", "保持负值", "Se mantuvo negativa", "नेगेटिव रहा", "마이너스 유지"],
    "{count} đổi trở lại": ["{count} reversed back", "{count} 次转回", "{count} revirtieron", "{count} वापस बदले", "{count}회 재반전"],
    "Chờ": ["Pending", "待定", "Pendiente", "लंबित", "대기"],
    "chưa chấm": ["not graded", "未结算", "sin calificar", "ग्रेड नहीं हुआ", "미채점"],
    "Tỉ số": ["Score", "比分", "Marcador", "स्कोर", "점수"],
    "Tuần từ {date}": ["Week of {date}", "{date} 当周", "Semana del {date}", "{date} का सप्ताह", "{date} 주간"],
    "Kèo đã qua theo mức đồng thuận": ["Past picks by consensus level", "按共识程度划分的历史投注", "Jugadas pasadas por nivel de consenso", "सहमति स्तर के अनुसार पुराने पिक्स", "동의율별 지난 픽"],
    "Side đa số thắng": ["Majority side won", "多数方获胜", "Ganó el lado mayoritario", "बहुमत साइड जीती", "다수 쪽 승"],
    "Side đa số thua": ["Majority side lost", "多数方落败", "Perdió el lado mayoritario", "बहुमत साइड हारी", "다수 쪽 패"],
    "Dưới 75%: {record}": ["Below 75%: {record}", "低于 75%：{record}", "Menos de 75 %: {record}", "75% से कम: {record}", "75% 미만: {record}"],
    "Từ 75%: {record}": ["75% and above: {record}", "75% 及以上：{record}", "75 % o más: {record}", "75% और ऊपर: {record}", "75% 이상: {record}"],
    "ngưỡng 75%": ["75% threshold", "75% 门槛", "umbral del 75 %", "75% सीमा", "75% 기준"],
    "Chưa có kèo": ["No picks yet", "暂无投注", "Aún no hay jugadas", "अभी कोई पिक नहीं", "아직 픽 없음"],
    "{rate}% expert cùng phía": ["{rate}% of experts on one side", "{rate}% 专家同边", "{rate}% de expertos del mismo lado", "{rate}% विशेषज्ञ एक साइड", "전문가 {rate}% 같은 쪽"],
    "{count} kèo theo cách Mon–Fri/Sat–Sun": ["{count} picks using the Mon–Fri/Sat–Sun method", "{count} 个采用工作日/周末策略的投注", "{count} jugadas con el método lun.–vie./sáb.–dom.", "Mon–Fri/Sat–Sun तरीके के {count} पिक्स", "평일/주말 방식 {count}픽"],
    "Ngược {pick}": ["Fade {pick}", "反向 {pick}", "Ir contra {pick}", "{pick} के विरुद्ध", "{pick} 반대"],
    "Kết quả theo bên đông: {record}": ["Follow-majority result: {record}", "跟随多数结果：{record}", "Resultado siguiendo a la mayoría: {record}", "बहुमत फ़ॉलो नतीजा: {record}", "다수 따르기 결과: {record}"],
    "Kết quả đánh ngược bên đông: {record}": ["Fade-majority result: {record}", "反向多数结果：{record}", "Resultado contra la mayoría: {record}", "बहुमत फ़ेड नतीजा: {record}", "다수 반대 결과: {record}"],
    "Kết quả cách này": ["Method result", "该策略结果", "Resultado del método", "इस तरीके का नतीजा", "방식 결과"],
    "Kết quả đánh ngược bên đông cuối tuần": ["Weekend fade-majority result", "周末反向多数结果", "Resultado de ir contra la mayoría el fin de semana", "सप्ताहांत बहुमत फ़ेड नतीजा", "주말 다수 반대 결과"],
    "Kết quả theo bên đông trong tuần": ["Weekday follow-majority result", "工作日跟随多数结果", "Resultado de seguir a la mayoría entre semana", "कार्यदिवस बहुमत फ़ॉलो नतीजा", "평일 다수 따르기 결과"],
    "Trước": ["Previous", "上一页", "Anterior", "पिछला", "이전"],
    "Chưa có kèo 2H": ["No second-half picks", "暂无下半场投注", "No hay jugadas de segunda mitad", "कोई 2H पिक नहीं", "후반 픽 없음"],
    "{days} ngày · {games} trận": ["{days} days · {games} games", "{days} 天 · {games} 场", "{days} días · {games} partidos", "{days} दिन · {games} मैच", "{days}일 · {games}경기"],
    "Chưa có trận đã chấm": ["No graded games yet", "暂无已结算比赛", "Aún no hay partidos calificados", "अभी कोई ग्रेडेड मैच नहीं", "아직 채점된 경기 없음"],
    "{count} trận": ["{count} games", "{count} 场", "{count} partidos", "{count} मैच", "{count}경기"],
    "⏱ Giờ": ["⏱ Time", "⏱ 时间", "⏱ Hora", "⏱ समय", "⏱ 시간"],
    "🔥 Tín hiệu": ["🔥 Signal", "🔥 信号", "🔥 Señal", "🔥 संकेत", "🔥 신호"],
    "Chưa có trận có line": ["No games with a line yet", "暂无有盘口的比赛", "Aún no hay partidos con línea", "अभी लाइन वाला कोई मैच नहीं", "아직 라인 있는 경기 없음"],
    "Mở {value}": ["Open {value}", "开盘 {value}", "Apertura {value}", "ओपन {value}", "오픈 {value}"],
    "{league}: chưa có dữ liệu đã chấm": ["{league}: no graded data yet", "{league}：暂无已结算数据", "{league}: aún no hay datos calificados", "{league}: अभी ग्रेडेड डेटा नहीं", "{league}: 아직 채점 데이터 없음"],
    "{league}: tuần {range} · mới nhất {latest}": ["{league}: weeks {range} · latest {latest}", "{league}：第 {range} 周 · 最新 {latest}", "{league}: semanas {range} · última {latest}", "{league}: सप्ताह {range} · नवीनतम {latest}", "{league}: {range}주 · 최신 {latest}"],
    "Tuần {week}": ["Week {week}", "第 {week} 周", "Semana {week}", "सप्ताह {week}", "{week}주 차"],
    "Chưa có dữ liệu cho bộ lọc này.": ["No data matches these filters.", "没有符合这些筛选条件的数据。", "No hay datos para estos filtros.", "इन फ़िल्टर के लिए कोई डेटा नहीं।", "이 필터에 맞는 데이터 없음."],
    "Chưa có kèo đã chấm.": ["No graded picks yet.", "暂无已结算投注。", "Aún no hay jugadas calificadas.", "अभी कोई ग्रेडेड पिक नहीं।", "아직 채점된 픽 없음."],
    "{count} kèo đã chấm": ["{count} graded picks", "{count} 个已结算投注", "{count} jugadas calificadas", "{count} ग्रेडेड पिक्स", "채점 {count}픽"],
    "Ngày (ET)": ["Date (ET)", "日期（美东时间）", "Fecha (ET)", "तारीख (ET)", "날짜(ET)"],
    "Picks (đa số/tổng)": ["Picks (majority/total)", "投注（多数/总数）", "Jugadas (mayoría/total)", "पिक्स (बहुमत/कुल)", "픽(다수/전체)"],
    "% đa số": ["Majority %", "多数占比", "% mayoría", "बहुमत %", "다수 비율"],
    "Kết quả đa số": ["Majority result", "多数方结果", "Resultado de la mayoría", "बहुमत नतीजा", "다수 결과"],
    "Kèo đội — Spread / Moneyline": ["Team picks — Spread / Moneyline", "球队投注 — 让分 / 独赢", "Jugadas de equipo — Spread / Moneyline", "टीम पिक्स — स्प्रेड / मनीलाइन", "팀 픽 — 스프레드 / 머니라인"],
    "Tuần {week}, {section}, {group}: % picks của side đa số và kết quả": ["Week {week}, {section}, {group}: majority-side pick rate and result", "第 {week} 周，{section}，{group}：多数方投注比例与结果", "Semana {week}, {section}, {group}: porcentaje del lado mayoritario y resultado", "सप्ताह {week}, {section}, {group}: बहुमत साइड पिक दर और नतीजा", "{week}주, {section}, {group}: 다수 쪽 픽 비율과 결과"],
    "Trang trước tuần {week} {section} {group}": ["Previous page for Week {week} {section} {group}", "第 {week} 周 {section} {group} 上一页", "Página anterior de semana {week} {section} {group}", "सप्ताह {week} {section} {group} का पिछला पेज", "{week}주 {section} {group} 이전 페이지"],
    "Trang sau tuần {week} {section} {group}": ["Next page for Week {week} {section} {group}", "第 {week} 周 {section} {group} 下一页", "Página siguiente de semana {week} {section} {group}", "सप्ताह {week} {section} {group} का अगला पेज", "{week}주 {section} {group} 다음 페이지"],
    "Danh sách {section}": ["{section} list", "{section} 列表", "Lista de {section}", "{section} सूची", "{section} 목록"],
    "Đang ghi": ["Recording", "记录中", "Registrando", "रिकॉर्ड हो रहा", "기록 중"],
    "Đạt": ["Qualified", "达标", "Califica", "योग्य", "충족"],
    "Bỏ": ["Drop", "排除", "Descartar", "हटाएँ", "제외"],
    "Chỉ theo dõi · 0u": ["Watch only · 0u", "仅关注 · 0u", "Solo seguimiento · 0u", "केवल निगरानी · 0u", "관찰만 · 0u"],
    "Tỷ số trên ESPN": ["Score on ESPN", "ESPN 比分", "Marcador en ESPN", "ESPN पर स्कोर", "ESPN 스코어"],
    "Tỷ lệ công chúng": ["Public betting splits", "公众投注分布", "Distribución de apuestas", "सार्वजनिक बेटिंग का वितरण", "대중 베팅 비율"],
    "Theo dõi tiếp": ["Keep tracking", "继续跟踪", "Seguir observando", "ट्रैक जारी रखें", "계속 추적"],
    "Chưa có kết quả": ["No results yet", "暂无结果", "Aún no hay resultados", "अभी नतीजे नहीं", "아직 결과 없음"],
    "ROI {roi} · {pending} đang chờ": ["ROI {roi} · {pending} pending", "ROI {roi} · {pending} 个待定", "ROI {roi} · {pending} pendientes", "ROI {roi} · {pending} लंबित", "ROI {roi} · {pending}개 대기"],
    "{method} đám đông · đặt {pick}": ["{method} the crowd · bet {pick}", "{method}多数方 · 投注 {pick}", "{method} a la mayoría · apostar {pick}", "भीड़ को {method} · {pick} पर बेट", "다수를 {method} · {pick} 베팅"],
    "Nhóm ngày": ["Day group", "日期组", "Grupo de días", "दिन समूह", "요일 그룹"],
    "Nhìn lại cả mùa": ["Full-season review", "全赛季回顾", "Revisión de toda la temporada", "पूरे सीज़न की समीक्षा", "전체 시즌 검토"],
    "chưa có": ["none yet", "暂无", "aún no hay", "अभी नहीं", "아직 없음"],
    "Đang chờ": ["Pending", "待定", "Pendiente", "लंबित", "대기 중"],
    "Cách đánh": ["Method", "策略", "Método", "तरीका", "방식"],
    "Ngược (Sat–Sun)": ["Fade (Sat–Sun)", "反向（周六至周日）", "Ir en contra (sáb.–dom.)", "फ़ेड (Sat–Sun)", "반대(토–일)"],
    "Kèo đang chờ": ["Pending picks", "待定投注", "Jugadas pendientes", "लंबित पिक्स", "대기 픽"],
    "Hiệu quả nhất hiện tại": ["Best performer now", "当前表现最佳", "Mejor rendimiento actual", "अभी सबसे प्रभावी", "현재 최고 성과"],
    "CHƯA CÓ KẾT QUẢ": ["NO RESULTS YET", "暂无结果", "SIN RESULTADOS", "अभी नतीजे नहीं", "아직 결과 없음"],
    "ĐANG XANH": ["PROFITABLE", "盈利中", "RENTABLE", "लाभ में", "수익 중"],
    "ĐANG ĐỎ": ["UNPROFITABLE", "亏损中", "EN PÉRDIDAS", "घाटे में", "손실 중"],
    "HÒA VỐN": ["BREAK-EVEN", "盈亏平衡", "EQUILIBRIO", "ब्रेक-ईवन", "손익분기"],
    "Ghi trước (W-L-P)": ["Recorded (W-L-P)", "预先记录（胜-负-走）", "Registrado (G-P-N)", "रिकॉर्ड (W-L-P)", "사전 기록(W-L-P)"],
    "Tiến độ": ["Progress", "进度", "Progreso", "प्रगति", "진행"],
    "2 quy tắc ngược nhau": ["Two conflicting rules", "两条相反规则", "Dos reglas opuestas", "दो विपरीत नियम", "상반된 규칙 2개"],
    "Line lúc ghi": ["Line when recorded", "记录时盘口", "Línea al registrar", "रिकॉर्ड की लाइन", "기록 당시 라인"],
    "Căn cứ": ["Basis", "依据", "Base", "आधार", "근거"],
    "Ghi lúc": ["Recorded at", "记录时间", "Registrado a las", "रिकॉर्ड समय", "기록 시각"],
    "Line tham chiếu cuối": ["Final reference line", "最终参考盘口", "Línea de referencia final", "अंतिम संदर्भ लाइन", "최종 기준 라인"],
    "% picks cùng side": ["% picks on the same side", "同边投注占比", "% de jugadas del mismo lado", "एक साइड के पिक्स %", "같은 쪽 픽 %"],
    "Đánh ngược win%": ["Fade win rate", "反向胜率", "Tasa de victoria al ir en contra", "फ़ेड जीत दर", "반대 승률"],
    "ROI đánh ngược": ["Fade ROI", "反向 ROI", "ROI al ir en contra", "फ़ेड ROI", "반대 ROI"],
    "Tất cả tuần": ["All weeks", "所有周", "Todas las semanas", "सभी सप्ताह", "전체 주"],
    "Chưa có kèo NBA sắp đá từ {count} picks.": ["No upcoming NBA games have at least {count} picks.", "暂无至少 {count} 个投注的 NBA 即将开始比赛。", "No hay próximos partidos NBA con al menos {count} jugadas.", "कम से कम {count} पिक्स वाला कोई आगामी NBA मैच नहीं।", "픽 {count}개 이상인 예정 NBA 경기 없음."],
    "Theo đa số: {record}": ["Follow majority: {record}", "跟随多数：{record}", "Seguir a la mayoría: {record}", "बहुमत फ़ॉलो: {record}", "다수 따르기: {record}"],
    "Chưa có kèo nào đã chấm": ["No graded picks yet", "暂无已结算投注", "Aún no hay jugadas calificadas", "अभी कोई ग्रेडेड पिक नहीं", "아직 채점된 픽 없음"],
    "Đa số chọn": ["Majority pick", "多数选择", "Elección mayoritaria", "बहुमत की पसंद", "다수 선택"],
    "Chưa có trận NBA sắp đá nào có picks.": ["No upcoming NBA games have picks.", "暂无有投注的 NBA 即将开始比赛。", "No hay próximos partidos NBA con jugadas.", "किसी आगामी NBA मैच में पिक्स नहीं हैं।", "픽 있는 예정 NBA 경기 없음."],
    "Đồng thuận (n/n)": ["Unanimous (n/n)", "全体一致（n/n）", "Unánime (n/n)", "सर्वसम्मति (n/n)", "만장일치(n/n)"],
    "Không đồng thuận": ["Not unanimous", "非全体一致", "No unánime", "सर्वसम्मति नहीं", "만장일치 아님"],
    "NCAAF total ban ngày: đánh ngược consensus": ["NCAAF daytime total: fade the consensus", "NCAAF 白天场 total：反向共识", "Total NCAAF de día: ir contra el consenso", "NCAAF दिन का total: consensus के विपरीत", "NCAAF 낮 경기 total: 컨센서스 반대"],
    "Total ban ngày: đánh ngược consensus": ["Daytime total: fade the consensus", "白天场 total：反向共识", "Total de día: ir contra el consenso", "दिन का total: consensus के विपरीत", "낮 경기 total: 컨센서스 반대"],
    "NCAAF spread: đánh ngược consensus đội khách underdog": ["NCAAF spread: fade the consensus on away underdogs", "NCAAF spread：反向客队 underdog 共识", "Spread NCAAF: ir contra el consenso con visitante underdog", "NCAAF spread: away underdog पर consensus के विपरीत", "NCAAF spread: 원정 underdog 컨센서스 반대"],
    "Spread: đánh ngược consensus đội khách underdog": ["Spread: fade the consensus on away underdogs", "Spread：反向客队 underdog 共识", "Spread: ir contra el consenso con visitante underdog", "Spread: away underdog पर consensus के विपरीत", "Spread: 원정 underdog 컨센서스 반대"],
    "NCAAF spread: Mon–Fri theo đa số, Sat–Sun đánh ngược": ["NCAAF spread: follow the majority Mon–Fri, fade it Sat–Sun", "NCAAF spread：周一至周五跟随多数，周六至周日反向", "Spread NCAAF: seguir a la mayoría lun.–vie., ir en contra sáb.–dom.", "NCAAF spread: Mon–Fri बहुमत के साथ, Sat–Sun विपरीत", "NCAAF spread: 월–금 다수 추종, 토–일 반대"],
    "Spread: Mon–Fri theo đa số, Sat–Sun đánh ngược": ["Spread: follow the majority Mon–Fri, fade it Sat–Sun", "Spread：周一至周五跟随多数，周六至周日反向", "Spread: seguir a la mayoría lun.–vie., ir en contra sáb.–dom.", "Spread: Mon–Fri बहुमत के साथ, Sat–Sun विपरीत", "Spread: 월–금 다수 추종, 토–일 반대"],
    "Spread: theo đa số khi ≥ 10 expert một phía": ["Spread: follow the majority when ≥ 10 experts are on one side", "Spread：一方 ≥ 10 位专家时跟随多数", "Spread: seguir a la mayoría con ≥ 10 expertos en un lado", "Spread: एक तरफ़ ≥ 10 expert हों तो बहुमत के साथ", "Spread: 한쪽에 전문가 ≥ 10명이면 다수 추종"],
    "NFL spread: theo đa số khi ≥ 10 expert một phía": ["NFL spread: follow the majority when ≥ 10 experts are on one side", "NFL spread：一方 ≥ 10 位专家时跟随多数", "Spread NFL: seguir a la mayoría con ≥ 10 expertos en un lado", "NFL spread: एक तरफ़ ≥ 10 expert हों तो बहुमत के साथ", "NFL spread: 한쪽에 전문가 ≥ 10명이면 다수 추종"],
    "Spread mở +, close −: theo đội đổi thành favorite": ["Spread opens +, closes −: follow the team that became the favorite", "Spread 开盘 +、收盘 −：跟随变成 favorite 的球队", "Spread abre +, cierra −: seguir al equipo que pasó a favorite", "Spread + पर खुला, − पर बंद: favorite बनी टीम के साथ", "Spread 오픈 +, 마감 −: favorite가 된 팀 추종"],
    "Trận đá trước 19:00 giờ miền Đông, kèo total có đa số expert (≥ 3) về một bên → đặt bên còn lại.": ["Kickoff before 19:00 ET and the total has an expert majority (≥ 3) on one side → bet the other side.", "比赛在美东 19:00 前开球，且 total 有专家多数（≥ 3）站一边 → 投另一边。", "Partido antes de las 19:00 ET y el total tiene mayoría de expertos (≥ 3) en un lado → apostar al otro lado.", "मैच 19:00 ET से पहले और total पर expert बहुमत (≥ 3) एक तरफ़ → दूसरी तरफ़ बेट।", "동부 19:00 이전 경기이고 total에 전문가 다수(≥ 3)가 한쪽 → 반대쪽 베팅."],
    "Kèo total có % tiền cao hơn % số bet từ {gap} điểm ở một bên → đặt bên đó.": ["One side of the total has a money % at least {gap} points above its bet % → bet that side.", "total 某一边的资金 % 比注数 % 高 {gap} 点以上 → 投该边。", "Un lado del total tiene % de dinero al menos {gap} puntos sobre su % de apuestas → apostar a ese lado.", "total की एक तरफ़ money % उसके bet % से {gap}+ अंक ऊपर → उसी तरफ़ बेट।", "total 한쪽의 금액 %가 베팅 수 %보다 {gap}포인트 이상 높음 → 그쪽 베팅."],
    "Đa số expert (≥ 3) chọn spread đội khách và đội khách là underdog → đặt đội nhà (favorite).": ["The expert majority (≥ 3) takes the away spread and the away team is the underdog → bet the home team (favorite).", "专家多数（≥ 3）选客队 spread 且客队是 underdog → 投主队（favorite）。", "La mayoría de expertos (≥ 3) toma el spread visitante y el visitante es underdog → apostar al local (favorite).", "Expert बहुमत (≥ 3) away spread पर और away टीम underdog → home टीम (favorite) पर बेट।", "전문가 다수(≥ 3)가 원정 spread를 선택하고 원정이 underdog → 홈팀(favorite) 베팅."],
    "Kèo spread có ≥ 5 expert và một bên nhiều hơn: trận Mon–Fri (giờ miền Đông) → đặt bên đa số; trận Sat–Sun → đặt bên còn lại.": ["Spread with ≥ 5 experts and a majority: Mon–Fri games (ET) → bet the majority side; Sat–Sun games → bet the other side.", "spread 有 ≥ 5 位专家且一边更多：周一至周五（美东）→ 投多数方；周六至周日 → 投另一边。", "Spread con ≥ 5 expertos y mayoría: partidos lun.–vie. (ET) → apostar a la mayoría; sáb.–dom. → apostar al otro lado.", "Spread पर ≥ 5 expert और बहुमत: Mon–Fri मैच (ET) → बहुमत की तरफ़; Sat–Sun → दूसरी तरफ़।", "spread에 전문가 ≥ 5명이고 다수가 있음: 월–금 경기(ET) → 다수 쪽; 토–일 → 반대쪽."],
    "Kèo spread NFL có từ 10 expert trở lên cùng chọn một bên (và nhiều hơn bên kia) → đặt bên đó.": ["An NFL spread with 10 or more experts on one side (and more than the other side) → bet that side.", "NFL spread 有 10 位以上专家选同一边（且多于另一边）→ 投该边。", "Spread NFL con 10 o más expertos en un lado (y más que en el otro) → apostar a ese lado.", "NFL spread पर 10+ expert एक तरफ़ (और दूसरी तरफ़ से ज़्यादा) → उसी तरफ़ बेट।", "NFL spread에서 전문가 10명 이상이 한쪽(반대쪽보다 많음) → 그쪽 베팅."],
    "ESPN spread đầu tiên S21 thấy là điểm cộng, và line cuối trước giờ đá vẫn là điểm âm → theo chính đội đã đổi từ underdog thành favorite tại line close.": ["The first ESPN spread the S21 saw was plus points and the last line before kickoff is still minus → follow the team that went from underdog to favorite, at the closing line.", "S21 最早看到的 ESPN spread 为加分，开球前最后的 line 仍为减分 → 以收盘 line 跟随从 underdog 变为 favorite 的球队。", "El primer spread de ESPN que vio el S21 era positivo y la última línea antes del inicio sigue negativa → seguir al equipo que pasó de underdog a favorite, a la línea de cierre.", "S21 को दिखा पहला ESPN spread प्लस था और किकऑफ़ से पहले की आख़िरी line अब भी माइनस → underdog से favorite बनी टीम के साथ, closing line पर।", "S21이 처음 본 ESPN spread가 플러스였고 킥오프 전 마지막 line이 여전히 마이너스 → underdog에서 favorite가 된 팀을 마감 line으로 추종."],
    "{side}: {tickets}% số bet · {money}% tiền": ["{side}: {tickets}% of bets · {money}% of money", "{side}：注数 {tickets}% · 资金 {money}%", "{side}: {tickets}% de apuestas · {money}% del dinero", "{side}: {tickets}% bet · {money}% money", "{side}: 베팅 수 {tickets}% · 금액 {money}%"],
    "đa số {team} {votes} · Mon–Fri: theo": ["majority {team} {votes} · Mon–Fri: follow", "多数 {team} {votes} · 周一至周五：跟随", "mayoría {team} {votes} · lun.–vie.: seguir", "बहुमत {team} {votes} · Mon–Fri: साथ", "다수 {team} {votes} · 월–금: 추종"],
    "đa số {team} {votes} · Sat–Sun: đánh ngược": ["majority {team} {votes} · Sat–Sun: fade", "多数 {team} {votes} · 周六至周日：反向", "mayoría {team} {votes} · sáb.–dom.: en contra", "बहुमत {team} {votes} · Sat–Sun: विपरीत", "다수 {team} {votes} · 토–일: 반대"],
    "đa số": ["majority", "多数", "mayoría", "बहुमत", "다수"],
    "consensus {side} {votes} · đá {hour}h ET": ["consensus {side} {votes} · kickoff {hour}:00 ET", "共识 {side} {votes} · {hour}:00 ET 开球", "consenso {side} {votes} · inicio {hour}:00 ET", "consensus {side} {votes} · किकऑफ़ {hour}:00 ET", "컨센서스 {side} {votes} · {hour}:00 ET 킥오프"],
    "{team}: mở +{open} → hiện tại {line}; close phải giữ dấu âm": ["{team}: opened +{open} → now {line}; must still be minus at close", "{team}：开盘 +{open} → 现在 {line}；收盘须仍为负", "{team}: abrió +{open} → ahora {line}; debe seguir negativo al cierre", "{team}: +{open} पर खुला → अभी {line}; close पर माइनस रहना चाहिए", "{team}: 오픈 +{open} → 현재 {line}; 마감 때도 마이너스여야 함"],
    "theo bên đông": ["follow the majority", "跟随多数", "seguir a la mayoría", "बहुमत के साथ", "다수 추종"],
    "đánh ngược bên đông": ["fade the majority", "反向多数", "ir contra la mayoría", "बहुमत के विपरीत", "다수 반대"],
    "Mon–Fri · theo bên đông": ["Mon–Fri · follow the majority", "周一至周五 · 跟随多数", "Lun.–vie. · seguir a la mayoría", "Mon–Fri · बहुमत के साथ", "월–금 · 다수 추종"],
    "Sat–Sun · đánh ngược bên đông": ["Sat–Sun · fade the majority", "周六至周日 · 反向多数", "Sáb.–dom. · ir contra la mayoría", "Sat–Sun · बहुमत के विपरीत", "토–일 · 다수 반대"],
    "Mon–Fri · theo đám đông": ["Mon–Fri · follow the majority", "周一至周五 · 跟随多数", "Lun.–vie. · seguir a la mayoría", "Mon–Fri · बहुमत के साथ", "월–금 · 다수 추종"],
    "Sat–Sun · đánh ngược": ["Sat–Sun · fade the majority", "周六至周日 · 反向多数", "Sáb.–dom. · ir contra la mayoría", "Sat–Sun · बहुमत के विपरीत", "토–일 · 다수 반대"],
    "Trang {page}/{pages} · {count} dòng": ["Page {page}/{pages} · {count} rows", "第 {page}/{pages} 页 · {count} 行", "Página {page}/{pages} · {count} filas", "पेज {page}/{pages} · {count} पंक्तियाँ", "{page}/{pages}쪽 · {count}행"],
    "Trang {page}/{pages} · kèo {from}–{to}/{count}": ["Page {page}/{pages} · picks {from}–{to} of {count}", "第 {page}/{pages} 页 · 投注 {from}–{to}/{count}", "Página {page}/{pages} · jugadas {from}–{to} de {count}", "पेज {page}/{pages} · पिक {from}–{to}/{count}", "{page}/{pages}쪽 · 픽 {from}–{to}/{count}"],
    "Trên hòa vốn (đặt)": ["Above break-even (bet)", "高于盈亏平衡（投注）", "Sobre el punto de equilibrio (apostar)", "ब्रेक-ईवन से ऊपर (बेट)", "손익분기 이상 (베팅)"],
    "ⓘ Quy tắc 2H": ["ⓘ 2H rules", "ⓘ 2H 规则", "ⓘ Reglas 2H", "ⓘ 2H नियम", "ⓘ 2H 규칙"],
    "#{seed} vs đội thắng {a}/{b}": ["#{seed} vs winner of {a}/{b}", "#{seed} 对 {a}/{b} 胜者", "#{seed} vs ganador de {a}/{b}", "#{seed} vs {a}/{b} का विजेता", "#{seed} vs {a}/{b} 승자"],
    "Sat–Sun · ngược": ["Sat–Sun · Fade", "周六至周日 · 反向", "Sáb.–dom. · ir en contra", "Sat–Sun · फ़ेड", "토–일 · 반대"],
    "lịch sử": ["history", "历史", "historial", "इतिहास", "기록"],
    "Trên": ["Above", "高于", "Por encima", "ऊपर", "이상"],
    "Chưa đủ dữ liệu để kiểm tra dự báo": ["Not enough data to test the forecast", "数据不足，无法检验预测", "No hay suficientes datos para probar el pronóstico", "पूर्वानुमान जाँचने के लिए पर्याप्त डेटा नहीं", "예측을 검증할 데이터 부족"],
    "Dự báo có ích: kèo dự báo trên hòa vốn đi {record} ({rate})": ["Useful forecast: above-break-even picks went {record} ({rate})", "预测有效：高于盈亏平衡的投注战绩为 {record}（{rate}）", "Pronóstico útil: las jugadas sobre equilibrio fueron {record} ({rate})", "उपयोगी पूर्वानुमान: ब्रेक-ईवन से ऊपर पिक्स {record} ({rate})", "유효한 예측: 손익분기 이상 픽 {record}({rate})"],
    "Dự báo CHƯA đáng tin: kèo dự báo trên hòa vốn chỉ đi {record} ({rate})": ["Forecast NOT reliable yet: above-break-even picks only went {record} ({rate})", "预测尚不可靠：高于盈亏平衡的投注仅为 {record}（{rate}）", "Pronóstico AÚN no fiable: las jugadas sobre equilibrio solo fueron {record} ({rate})", "पूर्वानुमान अभी भरोसेमंद नहीं: ब्रेक-ईवन से ऊपर पिक्स केवल {record} ({rate})", "예측이 아직 신뢰할 수준 아님: 손익분기 이상 픽 {record}({rate})"],
    "Dự báo lúc đó": ["Forecast then", "当时预测", "Pronóstico entonces", "उस समय का पूर्वानुमान", "당시 예측"],
    "Kết quả thật": ["Actual result", "实际结果", "Resultado real", "वास्तविक नतीजा", "실제 결과"],
    "Dự báo TB": ["Average forecast", "平均预测", "Pronóstico medio", "औसत पूर्वानुमान", "평균 예측"],
    "Xác suất thắng": ["Win probability", "获胜概率", "Probabilidad de ganar", "जीत की संभावना", "승리 확률"],
    "Dựa trên": ["Based on", "依据", "Basado en", "आधार", "기준"],
    "{basis} ({count} kèo)": ["{basis} ({count} picks)", "{basis}（{count} 个投注）", "{basis} ({count} jugadas)", "{basis} ({count} पिक्स)", "{basis}({count}픽)"],
    "Chưa có kèo sắp đá nào theo cách của bạn (spread, ≥ 5 picks).": ["No upcoming picks match your method (spread, ≥ 5 picks).", "暂无符合你的策略的即将开始投注（让分，≥5 个投注）。", "No hay próximas jugadas que cumplan tu método (spread, ≥ 5 jugadas).", "आपकी रणनीति से मेल खाता कोई आगामी पिक नहीं (स्प्रेड, ≥5 पिक्स)।", "내 전략에 맞는 예정 픽 없음(스프레드, 5픽 이상)."],
    "Quá khứ": ["Historical", "历史", "Histórico", "ऐतिहासिक", "과거"],
    "Sau khi kéo về 50%": ["After shrinking toward 50%", "向 50% 收缩后", "Tras ajustar hacia 50 %", "50% की ओर समायोजन के बाद", "50% 쪽으로 보정 후"],
    "Seed hiện tại #{seed} · conference {record} · DIFF {diff}": ["Current seed #{seed} · conference {record} · DIFF {diff}", "当前种子 #{seed} · 联盟 {record} · 分差 {diff}", "Seed actual #{seed} · conferencia {record} · DIF {diff}", "मौजूदा सीड #{seed} · कॉन्फ़्रेंस {record} · DIFF {diff}", "현재 시드 #{seed} · 콘퍼런스 {record} · DIFF {diff}"],
    "Dự đoán của site": ["Site forecast", "本站预测", "Pronóstico del sitio", "साइट पूर्वानुमान", "사이트 예측"],
    "{facts} · xác suất cuối mùa {value}%": ["{facts} · end-of-season probability {value}%", "{facts} · 赛季末概率 {value}%", "{facts} · probabilidad final {value}%", "{facts} · सीज़न-अंत संभावना {value}%", "{facts} · 시즌 종료 확률 {value}%"],
    "Cuối mùa": ["End of season", "赛季末", "Fin de temporada", "सीज़न का अंत", "시즌 종료"],
    "Chờ xác định": ["To be determined", "待确定", "Por determinar", "निर्धारित होना बाकी", "미정"],
    "Seed #1 vs seed thấp nhất còn lại": ["Seed #1 vs lowest remaining seed", "1 号种子 vs 剩余最低种子", "Seed #1 vs el seed restante más bajo", "सीड #1 vs सबसे निचला बचा सीड", "1번 시드 vs 남은 최하위 시드"],
    "Hai đội thắng còn lại": ["Other two winners", "另外两支胜队", "Los otros dos ganadores", "बाकी दो विजेता", "나머지 두 승자"],
    "Đang tính lại 5.000 mô phỏng playoff…": ["Recalculating 5,000 playoff simulations…", "正在重新计算 5,000 次季后赛模拟…", "Recalculando 5.000 simulaciones de playoffs…", "5,000 प्लेऑफ़ सिमुलेशन फिर चल रहे हैं…", "플레이오프 5,000회 시뮬레이션 재계산 중…"],
    "Dữ liệu dự đoán đang được cập nhật": ["Forecast data is updating", "预测数据正在更新", "Los datos del pronóstico se están actualizando", "पूर्वानुमान डेटा अपडेट हो रहा है", "예측 데이터 업데이트 중"],
    "Hai cặp bán kết": ["Two semifinals", "两场半决赛", "Dos semifinales", "दो सेमीफ़ाइनल", "준결승 두 경기"],
    "Hai đội thắng bán kết": ["Two semifinal winners", "两支半决赛胜队", "Dos ganadores de semifinal", "दो सेमीफ़ाइनल विजेता", "준결승 승자 두 팀"],
    "Field dự đoán": ["Projected field", "预测入围名单", "Cuadro previsto", "अनुमानित फ़ील्ड", "예상 진출팀"],
    "Seed nay → dự đoán": ["Current seed → projected", "当前种子 → 预测", "Seed actual → previsto", "मौजूदा सीड → अनुमान", "현재 시드 → 예상"],
    "đang tính": ["calculating", "计算中", "calculando", "गणना जारी", "계산 중"],
    "Lên/xuống": ["Up/down", "升/降", "Sube/baja", "ऊपर/नीचे", "상승/하락"],
    "Unique hôm nay": ["Unique today", "今日独立访客", "Únicos hoy", "आज के यूनिक", "오늘 순 방문자"],
    "Active trong giờ": ["Active this hour", "本小时活跃", "Activos esta hora", "इस घंटे सक्रिय", "시간 내 활성"],
    "Phản hồi": ["Response", "响应", "Respuesta", "प्रतिक्रिया", "응답"],
    "Mục": ["Section", "栏目", "Sección", "सेक्शन", "항목"],
    "Lượt": ["Views", "浏览量", "Vistas", "व्यू", "조회"],
    "Vị trí": ["Location", "位置", "Ubicación", "स्थान", "위치"],
    "Kỳ": ["Period", "周期", "Periodo", "अवधि", "기간"],
    "Giờ": ["Hour", "小时", "Hora", "घंटा", "시간"],
    "Cảnh báo": ["Alerts", "警报", "Alertas", "अलर्ट", "경고"],
    "Thắng · chờ chấm": ["Win · awaiting grade", "获胜 · 等待结算", "Ganada · esperando calificación", "जीत · ग्रेड की प्रतीक्षा", "승 · 채점 대기"],
    "Thua · chờ chấm": ["Loss · awaiting grade", "落败 · 等待结算", "Perdida · esperando calificación", "हार · ग्रेड की प्रतीक्षा", "패 · 채점 대기"],
    "Hòa · chờ chấm": ["Push · awaiting grade", "走盘 · 等待结算", "Nula · esperando calificación", "पुश · ग्रेड की प्रतीक्षा", "푸시 · 채점 대기"],
    "Chưa có tin tức cho trận này.": ["No news for this game yet.", "本场比赛暂无新闻。", "Aún no hay noticias para este partido.", "इस मैच के लिए अभी कोई खबर नहीं।", "이 경기의 뉴스가 아직 없습니다."],
    "Chưa có chuyên gia nào chọn winner cho trận này.": ["No experts have picked a winner for this game.", "暂无专家选择本场胜者。", "Ningún experto ha elegido ganador para este partido.", "किसी विशेषज्ञ ने इस मैच का विजेता नहीं चुना।", "이 경기 승자를 고른 전문가가 없습니다."],
    "Thông tin trước trận và kết quả": ["Pregame information and result", "赛前信息与结果", "Información previa y resultado", "प्रीगेम जानकारी और नतीजा", "경기 전 정보 및 결과"],
    "Lịch sử line ESPN": ["ESPN line history", "ESPN 盘口历史", "Historial de líneas ESPN", "ESPN लाइन इतिहास", "ESPN 라인 기록"],
    "Đóng": ["Close", "关闭", "Cerrar", "बंद करें", "닫기"],
    "Mở": ["Open", "打开", "Abrir", "खोलें", "열기"],
    "Halftime": ["Halftime", "中场", "Descanso", "हाफटाइम", "하프타임"],
    "Dự báo 2H, chỉ theo dõi: line trước trận và số play hiệp 1 ({away} {awayPlays} · {home} {homePlays})": ["2H forecast, tracking only: pregame line and first-half plays ({away} {awayPlays} · {home} {homePlays})", "下半场预测（仅跟踪）：赛前盘口与上半场进攻次数（{away} {awayPlays} · {home} {homePlays}）", "Pronóstico 2T, solo seguimiento: línea previa y jugadas del primer tiempo ({away} {awayPlays} · {home} {homePlays})", "2H अनुमान, केवल ट्रैकिंग: मैच से पहले की लाइन और पहले हाफ के प्ले ({away} {awayPlays} · {home} {homePlays})", "후반 예측(추적용): 경기 전 라인과 전반 플레이 수 ({away} {awayPlays} · {home} {homePlays})"],
    "Chỉ theo dõi": ["Tracking only", "仅跟踪", "Solo seguimiento", "केवल ट्रैकिंग", "추적용"],
    "Thống kê hiệp 1 · ESPN": ["First-half stats · ESPN", "上半场数据 · ESPN", "Estadísticas del primer tiempo · ESPN", "पहले हाफ के आँकड़े · ESPN", "전반전 통계 · ESPN"],
    "Chỉ số": ["Statistic", "数据", "Estadística", "आँकड़ा", "통계"],
    "First downs": ["First downs", "首次进攻", "Primeros intentos", "फर्स्ट डाउन", "퍼스트 다운"],
    "Tổng yards": ["Total yards", "总码数", "Yardas totales", "कुल यार्ड", "총 야드"],
    "Yards mỗi lần chạy": ["Yards per rush", "每次冲球码数", "Yardas por carrera", "प्रति रश यार्ड", "러시당 야드"],
    "Mất bóng": ["Turnovers", "失误", "Pérdidas", "टर्नओवर", "턴오버"],
    "Third down": ["Third down", "第三档", "Tercer intento", "थर्ड डाउन", "서드 다운"],
    "Thời gian giữ bóng": ["Time of possession", "控球时间", "Tiempo de posesión", "पज़ेशन का समय", "공격 점유 시간"],
    "Ném rổ thành công/thử": ["Field goals made/attempted", "投篮命中/出手", "Tiros de campo anotados/intentados", "फील्ड गोल सफल/प्रयास", "야투 성공/시도"],
    "Tỷ lệ ném rổ": ["Field goal percentage", "投篮命中率", "Porcentaje de tiros de campo", "फील्ड गोल प्रतिशत", "야투 성공률"],
    "Ném 3 điểm thành công/thử": ["3-pointers made/attempted", "三分命中/出手", "Triples anotados/intentados", "3-पॉइंटर सफल/प्रयास", "3점 성공/시도"],
    "Tỷ lệ ném 3 điểm": ["3-point percentage", "三分命中率", "Porcentaje de triples", "3-पॉइंट प्रतिशत", "3점 성공률"],
    "Rebounds": ["Rebounds", "篮板", "Rebotes", "रिबाउंड", "리바운드"],
    "Assists": ["Assists", "助攻", "Asistencias", "असिस्ट", "어시스트"],
    "Điểm trong khu vực rổ": ["Points in the paint", "禁区得分", "Puntos en la zona", "पेंट में अंक", "페인트존 득점"],
    "Halftime · chờ 3rd": ["Halftime · waiting for the 3rd quarter", "中场休息 · 等待第三节", "Descanso · esperando el 3.er cuarto", "हाफटाइम · तीसरे क्वार्टर की प्रतीक्षा", "하프타임 · 3쿼터 대기"],
    "1st": ["1st", "第1节", "1.er cuarto", "पहला क्वार्टर", "1쿼터"],
    "2nd": ["2nd", "第2节", "2.º cuarto", "दूसरा क्वार्टर", "2쿼터"],
    "3rd": ["3rd", "第3节", "3.er cuarto", "तीसरा क्वार्टर", "3쿼터"],
    "4th": ["4th", "第4节", "4.º cuarto", "चौथा क्वार्टर", "4쿼터"],
    "OT": ["OT", "加时", "Prórroga", "ओवरटाइम", "연장"],
    "OT{number}": ["OT{number}", "第{number}加时", "Prórroga {number}", "ओवरटाइम {number}", "연장 {number}"],
    "Điểm từng hiệp": ["Period scores", "各节比分", "Marcador por periodo", "पीरियड स्कोर", "쿼터별 점수"],
    "Vạch first down": ["First-down line", "首攻线", "Línea de primer down", "फर्स्ट-डाउन लाइन", "퍼스트다운 라인"],
    "Đợt tấn công hiện tại": ["Current drive", "当前进攻回合", "Serie ofensiva actual", "मौजूदा ड्राइव", "현재 드라이브"],
    "cầm banh": ["has possession", "拥有球权", "tiene la posesión", "के पास गेंद", "공격권"],
    "Đang cập nhật vị trí banh": ["Updating ball position", "正在更新球的位置", "Actualizando la posición del balón", "गेंद की स्थिति अपडेट हो रही है", "공 위치 업데이트 중"],
    "banh tại {spot}": ["ball at {spot}", "球在 {spot}", "balón en {spot}", "गेंद {spot} पर", "공 위치 {spot}"],
    "vị trí banh": ["ball position", "球的位置", "posición del balón", "गेंद की स्थिति", "공 위치"],
    "hiệp {period}": ["period {period}", "第 {period} 节", "periodo {period}", "पीरियड {period}", "{period}쿼터"],
    "{result} của {team} tại vị trí cú ném do ESPN cung cấp": ["{team} {result} at the ESPN-provided shot location", "{team} {result}，投篮位置由 ESPN 提供", "{result} de {team} en la ubicación de tiro de ESPN", "ESPN द्वारा दिए शॉट स्थान पर {team} {result}", "ESPN 제공 슛 위치에서 {team} {result}"],
    "Bạn đặt": ["Your pick", "你的投注", "Tu apuesta", "आपका पिक", "내 베팅"],
    "Line hiệp 2 đã khóa lúc halftime": ["Second-half line locked at halftime", "下半场盘口已在中场锁定", "Línea de segunda mitad bloqueada al descanso", "2H लाइन हाफटाइम पर लॉक", "후반 라인 하프타임 고정"],
    "Line hiệp 2 suy ra từ live odds toàn trận của ESPN": ["Second-half line inferred from ESPN full-game live odds", "下半场盘口由 ESPN 全场实时赔率推算", "Línea de segunda mitad inferida de las cuotas live de ESPN", "2H लाइन ESPN फुल-गेम लाइव ऑड्स से अनुमानित", "후반 라인 ESPN 전체 경기 라이브 배당에서 추정"],
    "Line hiệp 2 trực tiếp": ["Direct second-half line", "直接下半场盘口", "Línea directa de segunda mitad", "सीधी 2H लाइन", "직접 후반 라인"],
    "Hết trận": ["Final", "完场", "Final", "फ़ाइनल", "경기 종료"],
    "Hết trận · chờ chấm": ["Final · awaiting grade", "完场 · 等待结算", "Final · esperando calificación", "फ़ाइनल · ग्रेड की प्रतीक्षा", "경기 종료 · 채점 대기"],
    "Live odds {pick} qua ESPN": ["Live odds {pick} from ESPN", "ESPN 实时赔率 {pick}", "Cuotas en vivo {pick} de ESPN", "ESPN से लाइव ऑड्स {pick}", "ESPN 라이브 배당 {pick}"],
    "{games} trận · {wins} thắng · {losses} thua · {pushes} hòa": ["{games} games · {wins} wins · {losses} losses · {pushes} pushes", "{games} 场 · {wins} 胜 · {losses} 负 · {pushes} 走盘", "{games} partidos · {wins} ganadas · {losses} perdidas · {pushes} nulas", "{games} मैच · {wins} जीत · {losses} हार · {pushes} पुश", "{games}경기 · {wins}승 · {losses}패 · {pushes}푸시"],
    "Banh tại {spot}": ["Ball at {spot}", "球在 {spot}", "Balón en {spot}", "गेंद {spot} पर", "공 위치 {spot}"],
    "cướp banh": ["turnover forced", "造成失误", "provocó una pérdida", "टर्नओवर कराया", "턴오버 유도"],
    "mất banh": ["turned it over", "失误丢球", "perdió el balón", "टर्नओवर किया", "턴오버"],
    "đá trượt": ["missed kick", "踢球未进", "falló el kick", "किक चूकी", "킥 실패"],
    "{team} cướp banh": ["{team} interception", "{team} 抄截", "{team} intercepta", "{team} इंटरसेप्शन", "{team} 인터셉트"],
    "{team} mất banh": ["{team} loses the ball", "{team} 丢球", "{team} pierde el balón", "{team} गेंद गंवाता है", "{team} 공을 잃음"],
    "{team} đá trượt": ["{team} misses the kick", "{team} 踢球未进", "{team} falla el kick", "{team} किक चूकता है", "{team} 킥 실패"],
    "TOUCHDOWN": ["TOUCHDOWN", "达阵", "TOUCHDOWN", "टचडाउन", "터치다운"],
    "FIELD GOAL": ["FIELD GOAL", "射门得分", "GOL DE CAMPO", "फील्ड गोल", "필드골"],
    "FIELD GOAL MISSED": ["MISSED FIELD GOAL", "射门未中", "GOL DE CAMPO FALLADO", "फील्ड गोल चूका", "필드골 실패"],
    "INTERCEPTION": ["INTERCEPTION", "抄截", "INTERCEPCIÓN", "इंटरसेप्शन", "인터셉트"],
    "FUMBLE": ["FUMBLE", "掉球", "FUMBLE", "फंबल", "펌블"],
    "{team} thua ATS 1H": ["{team} lost first-half ATS", "{team} 上半场 ATS 输盘", "{team} perdió ATS en la primera mitad", "{team} पहले हाफ ATS में हारा", "{team} 전반 ATS 미적중"],
    "1H Under": ["First-half Under", "上半场小分", "Under en la primera mitad", "पहले हाफ का अंडर", "전반 언더"],
    "1H Over": ["First-half Over", "上半场大分", "Over en la primera mitad", "पहले हाफ का ओवर", "전반 오버"],
    "1H Push": ["First-half push", "上半场走盘", "Nula en la primera mitad", "पहले हाफ का पुश", "전반 푸시"],
    "Bạn đặt {pick} · đang {state}": ["Your pick: {pick} · {state}", "你的投注：{pick} · {state}", "Tu apuesta: {pick} · {state}", "आपका पिक: {pick} · {state}", "내 베팅: {pick} · {state}"],
    "Chạm để tắt": ["Tap to dismiss", "点击关闭", "Toca para cerrar", "बंद करने के लिए टैप करें", "탭하여 닫기"],
    "Halftime · {time}": ["Halftime · {time}", "中场 · {time}", "Descanso · {time}", "हाफटाइम · {time}", "하프타임 · {time}"],
    "Vị trí live": ["Live position", "实时位置", "Posición en vivo", "लाइव स्थिति", "라이브 위치"],
    "{team} cầm banh": ["{team} has possession", "{team} 拥有球权", "{team} tiene la posesión", "{team} के पास गेंद", "{team} 공격권"],
    "ESPN win probability": ["ESPN win probability", "ESPN 获胜概率", "Probabilidad de victoria de ESPN", "ESPN जीत की संभावना", "ESPN 승리 확률"],
    "RED ZONE": ["RED ZONE", "红区", "ZONA ROJA", "रेड ज़ोन", "레드존"],
    "Red zone": ["Red zone", "红区", "Zona roja", "रेड ज़ोन", "레드존"],
    "Cluster chart thắng thua theo tỷ lệ expert trong tuần": ["Weekday wins and losses by expert-consensus rate", "工作日按专家共识比例的胜负图", "Victorias y derrotas entre semana por consenso experto", "कार्यदिवस विशेषज्ञ सहमति दर से जीत-हार चार्ट", "평일 전문가 동의율별 승패 차트"],
    "Cluster chart thắng thua theo tỷ lệ expert cuối tuần": ["Weekend wins and losses by expert-consensus rate", "周末按专家共识比例的胜负图", "Victorias y derrotas del fin de semana por consenso experto", "सप्ताहांत विशेषज्ञ सहमति दर से जीत-हार चार्ट", "주말 전문가 동의율별 승패 차트"],
    "Win% theo phong độ lúc pick": ["Win rate by form at pick time", "按投注时状态统计的胜率", "Porcentaje de victoria según la forma al elegir", "पिक के समय फ़ॉर्म के अनुसार जीत दर", "픽 당시 흐름별 승률"],
    " – {pushes} hòa": [" – {pushes} pushes", " – {pushes} 走盘", " – {pushes} nulas", " – {pushes} पुश", " – {pushes}푸시"],
    "Chưa đủ mẫu (< 20 kèo)": ["Sample too small (< 20 picks)", "样本不足（少于 20 个投注）", "Muestra insuficiente (< 20 jugadas)", "नमूना छोटा है (< 20 पिक्स)", "표본 부족(20픽 미만)"],
    "Trend weekday 3 trên 3 hoặc 3 trên 4": ["Weekday trend: 3 of 3 or 3 of 4", "工作日趋势：3/3 或 3/4", "Tendencia entre semana: 3 de 3 o 3 de 4", "कार्यदिवस ट्रेंड: 3 में 3 या 4 में 3", "평일 추세: 3/3 또는 3/4"],
    "Spread mở dương, close giữ âm": ["Spread opened positive and stayed negative at close", "让分开盘为正，收盘保持为负", "El spread abrió positivo y cerró aún negativo", "स्प्रेड पॉज़िटिव खुला और क्लोज़ पर नेगेटिव रहा", "스프레드 플러스 오픈 후 마이너스 클로즈 유지"],
    "Spread mở dương và close âm": ["Spread opened positive and closed negative", "让分开盘为正、收盘为负", "El spread abrió positivo y cerró negativo", "स्प्रेड पॉज़िटिव खुला और नेगेटिव क्लोज़ हुआ", "스프레드 플러스 오픈 후 마이너스 클로즈"],
    "giật": ["gusts", "阵风", "ráfagas", "झोंके", "돌풍"],
    "{currentStart} – {currentEnd} so với {priorStart} – {priorEnd} · chỉ dữ liệu đã chấm": ["{currentStart} – {currentEnd} vs {priorStart} – {priorEnd} · graded data only", "{currentStart} – {currentEnd} 对比 {priorStart} – {priorEnd} · 仅已结算数据", "{currentStart} – {currentEnd} frente a {priorStart} – {priorEnd} · solo datos calificados", "{currentStart} – {currentEnd} बनाम {priorStart} – {priorEnd} · केवल ग्रेडेड डेटा", "{currentStart} – {currentEnd} vs {priorStart} – {priorEnd} · 채점 데이터만"],
    "Tuần từ": ["Week of", "起始周", "Semana del", "सप्ताह", "주간 시작"],
    "{count} kèo đã chấm · tuần {week}": ["{count} graded picks · Week {week}", "{count} 个已结算投注 · 第 {week} 周", "{count} jugadas calificadas · semana {week}", "{count} ग्रेडेड पिक्स · सप्ताह {week}", "채점 {count}픽 · {week}주"],
    "tốt hơn {better}/{count}": ["better {better}/{count}", "更好 {better}/{count}", "mejor {better}/{count}", "बेहतर {better}/{count}", "우수 {better}/{count}"],
    " · tốt hơn {better}/{count}": [" · better {better}/{count}", " · 更好 {better}/{count}", " · mejor {better}/{count}", " · बेहतर {better}/{count}", " · 우수 {better}/{count}"],
    "lỗi": ["error", "错误", "error", "त्रुटि", "오류"],
    "Donate bằng Zelle cho Hieu qua số 470-894-5321": ["Donate to Hieu by Zelle at 470-894-5321", "通过 Zelle 向 Hieu 捐赠：470-894-5321", "Donar a Hieu por Zelle al 470-894-5321", "Zelle से Hieu को 470-894-5321 पर दान करें", "Zelle 470-894-5321로 Hieu 후원"],
    "Donate bằng Venmo cho H13unguyen": ["Donate to H13unguyen by Venmo", "通过 Venmo 向 H13unguyen 捐赠", "Donar a H13unguyen por Venmo", "Venmo से H13unguyen को दान करें", "Venmo로 H13unguyen 후원"],
    "{clock} hiệp {period}": ["{clock} · period {period}", "{clock} · 第 {period} 节", "{clock} · periodo {period}", "{clock} · पीरियड {period}", "{clock} · {period}쿼터"],
    "Line hiệp 2 đã khóa {lines}": ["Locked second-half line {lines}", "已锁定下半场盘口 {lines}", "Línea de segunda mitad bloqueada {lines}", "लॉक 2H लाइन {lines}", "고정 후반 라인 {lines}"],
    "Line hiệp 2 suy ra {lines}": ["Inferred second-half line {lines}", "推算下半场盘口 {lines}", "Línea de segunda mitad inferida {lines}", "अनुमानित 2H लाइन {lines}", "추정 후반 라인 {lines}"],
    "{league} {away} tại {home}": ["{league} {away} at {home}", "{league} {away} 客场对 {home}", "{league} {away} en {home}", "{league} {away} @ {home}", "{league} {away} @ {home}"],
    "{team} đang cầm banh": ["{team} has possession", "{team} 拥有球权", "{team} tiene la posesión", "{team} के पास गेंद", "{team} 공격권"],
    "Điểm từng hiệp {away} và {home}": ["Period scores for {away} and {home}", "{away} 与 {home} 的各节比分", "Marcador por periodo de {away} y {home}", "{away} और {home} के पीरियड स्कोर", "{away}와 {home}의 쿼터별 점수"],
    "Line hiệp 2 trực tiếp {lines}": ["Direct second-half line {lines}", "直接下半场盘口 {lines}", "Línea directa de segunda mitad {lines}", "सीधी 2H लाइन {lines}", "직접 후반 라인 {lines}"],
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
  const templateLiteralLength = (source) => source.replace(/\{[A-Za-z0-9_]+\}/g, "").length;
  // Called with their variables only (a direct lookup). Scanning free text with them rewrote any sentence that
  // holds the word: "… hiện tại vẫn …" became "… hiện at vẫn …".
  const DIRECT_ONLY = new Set(["{league} {away} tại {home}", "về {side}"]);
  const templates = Object.keys(rows).filter((value) => value.includes("{") && !DIRECT_ONLY.has(value))
    .sort((a, b) => templateLiteralLength(b) - templateLiteralLength(a) || b.length - a.length)
    .map((source) => {
    const groups = [], literals = [], literalMinGaps = [], parts = source.split(/(\{[A-Za-z0-9_]+\})/);
    const escape = (part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    let pattern = "", minimumGap = 0;
    for (let i = 0; i < parts.length; i += 1) {
      const match = parts[i].match(/^\{([A-Za-z0-9_]+)\}$/);
      if (!match) {
        if (parts[i]) { literals.push(parts[i]); literalMinGaps.push(minimumGap); minimumGap = 0; pattern += escape(parts[i]); }
        continue;
      }
      const keys = [match[1]];
      // Adjacent lazy groups have exponentially many partitions. Their first
      // groups always capture one code unit, leaving the remainder to the last.
      while (parts[i + 1] === "" && /^\{[A-Za-z0-9_]+\}$/.test(parts[i + 2] || "")) {
        keys.push(parts[i + 2].slice(1, -1)); i += 2;
      }
      groups.push(keys);
      minimumGap += keys.length;
      pattern += keys.length === 1 ? "(.+?)" : `(.{${keys.length},}?)`;
    }
    return { source, groups, literals, literalMinGaps, minimumTail: minimumGap,
      literalPatterns: literals.map((part) => new RegExp(escape(part), "i")),
      pattern: new RegExp(`^${pattern}$`), patternInsensitive: new RegExp(`^${pattern}$`, "i") };
  });

  // A translated or unrelated string often shares punctuation with a template
  // but lacks one of its required words. Reject it before invoking the variable
  // regex: otherwise long live-score descriptions can cause catastrophic
  // backtracking on the browser's main thread.
  const hasTemplateLiterals = (value, template, insensitive) => {
    let position = 0;
    for (let i = 0; i < template.literals.length; i += 1) {
      const literal = template.literals[i];
      // Each placeholder consumes at least one UTF-16 code unit in the original
      // regex. Starting after that minimum cannot skip a valid match.
      position += template.literalMinGaps[i];
      if (position > value.length) return false;
      if (insensitive) {
        const match = template.literalPatterns[i].exec(value.slice(position));
        if (!match) return false;
        position += match.index + match[0].length;
      } else {
        const index = value.indexOf(literal, position);
        if (index < 0) return false;
        position = index + literal.length;
      }
    }
    return value.length - position >= template.minimumTail;
  };

  const normalize = (value) => {
    const short = String(value || "").trim().toLowerCase().split(/[-_]/)[0];
    return LOCALES.includes(short) ? short : null;
  };
  const localeFromUrl = () => {
    try {
      const search = String(root.location && root.location.search || "");
      const match = search.match(/(?:^\?|&)lang=([^&]*)/i);
      return match ? normalize(decodeURIComponent(match[1].replace(/\+/g, " "))) : null;
    } catch (_) { return null; }
  };
  const localeFromDevice = () => {
    try {
      const navigator = root.navigator || {};
      const candidates = Array.isArray(navigator.languages) ? [...navigator.languages] : [];
      if (navigator.language) candidates.push(navigator.language);
      for (const candidate of candidates) {
        const locale = normalize(candidate);
        if (locale) return locale;
      }
    } catch (_) { /* Fall back to Vietnamese when browser language access is unavailable. */ }
    return null;
  };
  const storage = () => { try { return root.localStorage || null; } catch (_) { return null; } };
  const sharedLocale = localeFromUrl();
  const deviceLocale = localeFromDevice();
  let current = (() => {
    try { return sharedLocale || normalize(storage() && storage().getItem(STORAGE_KEY)) || deviceLocale || "vi"; }
    catch (_) { return sharedLocale || deviceLocale || "vi"; }
  })();
  // Vietnamese is the source language: until the page has been shown in another one, a DOM pass changes nothing.
  let leftSource = current !== "vi";
  // A shared `?lang=` link becomes this visitor's preference, so later data/design refreshes keep the same language.
  if (sharedLocale) {
    try { if (storage()) storage().setItem(STORAGE_KEY, sharedLocale); } catch (_) { /* private browsing */ }
  }
  // Bounded per-locale cache: live score strings change frequently, so never allow a 24/7 tab to grow it forever.
  const translationCache = new Map(LOCALES.map((locale) => [locale, new Map()]));
  const textSources = new WeakMap(), textRendered = new WeakMap(), elementRendered = new WeakMap();
  const attributeSources = new WeakMap(), attributeRendered = new WeakMap();
  const boundSelectors = new Set();

  const interpolate = (value, vars) => String(value).replace(/\{([A-Za-z0-9_]+)\}/g, (all, key) =>
    vars && Object.prototype.hasOwnProperty.call(vars, key) ? String(vars[key]) : all);
  const preserveCase = (source, translated) => source === source.toLocaleUpperCase("vi") && source !== source.toLocaleLowerCase("vi")
    ? translated.toLocaleUpperCase(TAGS[current]) : translated;
  const WORD_CHAR = /[\p{L}\p{N}_]/u, HAS_LETTER = /\p{L}/u, TRANSLATION_CACHE_MAX = 20000;
  // Each phrase's lower-case form and pattern, built once (they were rebuilt for every phrase of every string).
  let phrases = null;
  const phraseIndex = () => phrases || (phrases = sourcePhrases.map((phrase) => ({
    phrase, lowered: phrase.toLocaleLowerCase("vi"),
    pattern: new RegExp(phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "giu"),
    startsWithWord: WORD_CHAR.test(phrase[0] || ""), endsWithWord: WORD_CHAR.test(phrase.at(-1) || ""),
  })));
  function translateText(source, vars) {
    // Every dictionary key, template literal and phrase contains a letter, so a string without one (scores, odds,
    // units, dates) can never change: skip the template and phrase scans for it.
    if (!HAS_LETTER.test(source)) return interpolate(source, vars);
    const direct = dictionaries[current][source] || dictionaries.vi[source];
    if (direct) return interpolate(direct, vars);
    const caseKey = sourceByLower.get(source.toLocaleLowerCase("vi"));
    if (caseKey) return interpolate(preserveCase(source, dictionaries[current][caseKey] || caseKey), vars);
    // A text node between two tags keeps its spaces (" là mô hình … cao hơn."): the sentence itself is the key.
    const core = source.trim();
    if (core !== source && core && (dictionaries[current][core] || sourceByLower.has(core.toLocaleLowerCase("vi")))) {
      const at = source.indexOf(core);
      return source.slice(0, at) + translateText(core, vars) + source.slice(at + core.length);
    }
    // Try exact-case templates first so keys which only differ by capitalization retain the intended wording.
    // Within each pass, the most literal/specific pattern wins; otherwise a broad key such as `Tuần {week}`
    // can swallow an entire longer label before its exact template is considered.
    for (const insensitive of [false, true]) {
      for (const template of templates) {
        if (!hasTemplateLiterals(source, template, insensitive)) continue;
        const match = source.match(insensitive ? template.patternInsensitive : template.pattern);
        if (!match) continue;
        const values = Object.fromEntries(template.groups.flatMap((keys, index) => {
          const captured = match[index + 1];
          return keys.map((key, i) => [key, i === keys.length - 1 ? captured.slice(i) : captured.slice(i, i + 1)]);
        }));
        for (const key of Object.keys(values)) if (HAS_LETTER.test(values[key])) values[key] = translateText(values[key]);
        return interpolate(dictionaries[current][template.source] || template.source, { ...values, ...(vars || {}) });
      }
    }
    // Composite UI labels are common (for example "Ngày · Kết quả"). Replace the longest known phrases
    // first, while leaving team names, odds, expert names and other unknown data untouched.
    let translated = source, lower = source.toLocaleLowerCase("vi");
    for (const { phrase, lowered, pattern, startsWithWord, endsWithWord } of phraseIndex()) {
      if (!lower.includes(lowered)) continue;
      const next = translated.replace(pattern, (found, offset, full) => {
        if (startsWithWord && offset > 0 && WORD_CHAR.test(full[offset - 1])) return found;
        if (endsWithWord && offset + found.length < full.length && WORD_CHAR.test(full[offset + found.length])) return found;
        const target = dictionaries[current][phrase] || phrase;
        // A term that reads the same in this language ("Over", "Under", "Spread"…) is left as written: in an
        // already English sentence "over"/"under" are ordinary words ("turned the ball over"), not the bet.
        if (target === phrase && found.toLocaleLowerCase(current) === target.toLocaleLowerCase(current)) return found;
        return preserveCase(found, target);
      });
      if (next !== translated) { translated = next; lower = translated.toLocaleLowerCase("vi"); }
    }
    return interpolate(translated, vars);
  }
  // Lines and shares are written the Vietnamese way in the data ("-2,5", "52,4%"). A language that writes 2.5 gets
  // the point: one or two digits after the comma only, so "1,234 yards" in an English play text is left alone.
  const DECIMAL_COMMA = /(\d),(\d{1,2})(?!\d)/g;
  const pointLocale = () => current !== "vi" && current !== "es";
  const decimals = (value) => pointLocale() && value.includes(",") ? value.replace(DECIMAL_COMMA, "$1.$2") : value;
  function text(value, vars) {
    const source = String(value === null || value === undefined ? "" : value);
    if (current === "vi") return interpolate(source, vars);
    if (vars) return decimals(translateText(source, vars));
    const cache = translationCache.get(current);
    if (cache.has(source)) return cache.get(source);
    const translated = decimals(translateText(source));
    // Bounded, oldest first out: a full page has more than a few thousand distinct strings, and clearing the whole
    // cache when it filled up made every tab switch translate the page from scratch (3-9 s in English, Dec 2026).
    if (cache.size >= TRANSLATION_CACHE_MAX) cache.delete(cache.keys().next().value);
    cache.set(source, translated);
    return translated;
  }
  // Only write <html lang> when it changes: even an unchanged write makes the browser restyle the whole page, and
  // translateDOM ends with this after every render (tab switches froze ~2 s on phones, Dec 2026).
  function applyLang() {
    const html = root.document && root.document.documentElement;
    if (html && html.lang !== current) html.lang = current;
  }
  const attributeMap = (store, node) => {
    let map = store.get(node);
    if (!map) { map = new Map(); store.set(node, map); }
    return map;
  };
  const rememberText = (node, source, rendered) => {
    if (!node || typeof node !== "object") return;
    textSources.set(node, source); textRendered.set(node, rendered);
  };
  const writeAttribute = (node, attr, source) => {
    const next = text(source), sources = attributeMap(attributeSources, node);
    const rendered = attributeMap(attributeRendered, node);
    sources.set(attr, source); rendered.set(attr, next);
    if (typeof node.getAttribute === "function" && node.getAttribute(attr) === next) return 0;
    node.setAttribute(attr, next); return 1;
  };
  const selectorLabel = (select) => {
    if (!select) return;
    select.value = current;
    writeAttribute(select, "aria-label", "Ngôn ngữ");
    writeAttribute(select, "title", "Ngôn ngữ");
  };
  function dispatchLocaleChange() {
    const detail = { locale: current, localeTag: TAGS[current] }, doc = root.document;
    let event = null;
    try {
      if (typeof root.CustomEvent === "function") event = new root.CustomEvent("actions:localechange", { detail });
      else if (doc && typeof doc.createEvent === "function") {
        event = doc.createEvent("CustomEvent"); event.initCustomEvent("actions:localechange", false, false, detail);
      }
      const target = typeof root.dispatchEvent === "function" ? root
        : doc && typeof doc.dispatchEvent === "function" ? doc : null;
      if (event && target) target.dispatchEvent(event);
    } catch (_) { /* An old browser must not block the locale switch. */ }
  }
  function syncUrlLocale(value) {
    try {
      const location = root.location, history = root.history;
      if (!location || !history || typeof history.replaceState !== "function") return;
      const Params = root.URLSearchParams || (typeof URLSearchParams === "function" ? URLSearchParams : null);
      if (!Params) return;
      const params = new Params(String(location.search || ""));
      params.set("lang", value);
      history.replaceState(history.state, "", `${location.pathname || ""}?${params.toString()}${location.hash || ""}`);
    } catch (_) { /* A malformed URL must not block the locale switch. */ }
  }
  function setLocale(value) {
    const next = normalize(value);
    if (!next) return false;
    const changed = next !== current; current = next;
    if (next !== "vi") leftSource = true;
    try { if (storage()) storage().setItem(STORAGE_KEY, current); } catch (_) { /* private browsing */ }
    if (changed) syncUrlLocale(current);
    applyLang();
    if (!changed) return false;
    if (root.document) translateDOM(root.document);
    for (const select of boundSelectors) selectorLabel(select);
    dispatchLocaleChange();
    return true;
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
    if (current === "vi" && !leftSource) { applyLang(); return 0; }
    let changed = 0;
    for (const node of all(target, "[data-i18n]")) {
      const source = node.getAttribute("data-i18n"), next = text(source);
      elementRendered.set(node, next);
      if (node.textContent !== next) { node.textContent = next; changed += 1; }
      const child = node.firstChild;
      if (child && child.nodeType === 3) rememberText(child, source, next);
    }
    for (const [marker, attr] of [["data-i18n-aria", "aria-label"], ["data-i18n-title", "title"], ["data-i18n-placeholder", "placeholder"]]) {
      for (const node of all(target, `[${marker}]`)) {
        changed += writeAttribute(node, attr, node.getAttribute(marker));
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
        if (typeof parent.closest === "function" && parent.closest("[data-i18n]")) continue;
        const currentValue = String(node.nodeValue ?? ""), lastRendered = textRendered.get(node);
        if (!textSources.has(node) || !textRendered.has(node) || currentValue !== lastRendered) textSources.set(node, currentValue);
        const source = textSources.get(node), next = text(source);
        textRendered.set(node, next);
        if (node.nodeValue !== next) { node.nodeValue = next; changed += 1; }
      }
      for (const node of all(target, "[aria-label],[title],[placeholder],[data-label]")) {
        if (typeof node.closest === "function" && node.closest("[data-i18n-skip]")) continue;
        for (const attr of ["aria-label", "title", "placeholder", "data-label"]) {
          if (!node.hasAttribute || !node.hasAttribute(attr)) continue;
          const marker = { "aria-label": "data-i18n-aria", title: "data-i18n-title",
            placeholder: "data-i18n-placeholder" }[attr];
          if (marker && node.hasAttribute(marker)) continue;
          const before = node.getAttribute(attr), sources = attributeMap(attributeSources, node);
          const rendered = attributeMap(attributeRendered, node), lastRendered = rendered.get(attr);
          if (!sources.has(attr) || !rendered.has(attr) || before !== lastRendered) sources.set(attr, before);
          const source = sources.get(attr), next = text(source);
          rendered.set(attr, next);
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
    boundSelectors.add(select); selectorLabel(select);
    const change = () => { setLocale(select.value); };
    select.addEventListener("change", change);
    return () => { boundSelectors.delete(select); select.removeEventListener("change", change); };
  }
  function observe(scope) {
    const target = scope || (root.document && root.document.body);
    const Observer = root.MutationObserver;
    if (!target || typeof Observer !== "function") return { disconnect() {} };
    const options = { subtree: true, childList: true, characterData: true, attributes: true,
      attributeFilter: ["data-i18n", "data-i18n-aria", "data-i18n-title", "data-i18n-placeholder",
        "aria-label", "title", "placeholder", "data-label"] };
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
        if (mutation.type === "characterData") {
          const node = mutation.target;
          if (!textRendered.has(node) || String(node.nodeValue ?? "") !== textRendered.get(node)) enqueue(node);
        }
        if (mutation.type === "attributes") {
          const node = mutation.target, attr = mutation.attributeName;
          const rendered = attributeRendered.get(node), value = node && node.getAttribute ? node.getAttribute(attr) : null;
          if (!rendered || !rendered.has(attr) || value !== rendered.get(attr)) enqueue(node);
        }
        if (mutation.type === "childList" && mutation.target
            && (!elementRendered.has(mutation.target) || mutation.target.textContent !== elementRendered.get(mutation.target))) {
          enqueue(mutation.target);
        }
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
  return Object.freeze({ STORAGE_KEY, LOCALES, TAGS, NAMES, dictionaries, DIRECT_ONLY, normalize, text, t: text,
    locale: () => current, localeTag: () => TAGS[current], setLocale, translateDOM, bindSelector, observe });
});
