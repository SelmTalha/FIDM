// FIDM extension texts. English is the default; the language is chosen in the
// popup and stored with chrome.storage.sync ("language"), so it stays chosen.
// Loaded by the popup, the background worker and the video button.

var FIDM_STRINGS = {
  en: {
    subtitle: "Free Internet Download Manager",
    checking: "Checking FIDM…",
    interceptTitle: "Take over browser downloads",
    interceptHint: "Files you download open in FIDM instead.",
    buttonTitle: "Show the button on videos",
    buttonHint: "“Download with FIDM” at the top right of a video.",
    languageTitle: "Language",
    openFidm: "Open FIDM",
    opening: "Opening FIDM…",
    openFailed: "FIDM could not be opened.",
    noWorker: "No answer from the extension's background worker.",
    connected: "Connected to FIDM {version}.",
    versionMismatch: "Versions differ: this extension is {extension}, FIDM is {app}. Close FIDM and start the new one, press ↻ on FIDM at chrome://extensions, then refresh your video pages.",
    notRunning: "FIDM {version} is installed but closed. Video buttons still work: the first download opens FIDM by itself (a few seconds). To keep it ready, turn on “Start FIDM when Windows starts” in FIDM’s Options.",
    noAnswer: "No answer from FIDM.",
    notInstalled: "FIDM's browser integration is not installed. Open FIDM → Browser → Install / Repair, then restart the browser.",
    forbidden: "This extension is not the one FIDM trusts. Load the extension folder that FIDM's Browser page opens.",
    exited: "FIDM's helper stopped unexpectedly. Details are in native-host.log in FIDM's data folder.",
    appNotRunning: "FIDM could not be started. Open FIDM once, then try again.",
    menuTitle: "Download with FIDM",
    videoButton: "Download with FIDM",
    videoButtonTitle: "Download this video with FIDM",
    chooseVersion: "Choose a version",
    playingNow: "Playing now",
    playingNowSuffix: "playing now",
    otherSource: "Other source",
    sent: "Sent to FIDM",
    reload: "FIDM's extension was updated. Reload this page and try again.",
    noAddress: "This video has no address FIDM can download.",
    loadingQualities: "Reading the video's qualities…",
    protected: "This video is protected (DRM). FIDM does not download protected videos.",
    live: "This is a live stream. Live streams cannot be downloaded yet.",
    noStreamYet: "FIDM has not found this video's stream. Refresh the page (F5), play the video for a few seconds, then try again.",
    youtubeFailed: "FIDM could not read this YouTube video ({reason}). Update yt-dlp in FIDM: Options → Advanced → Update yt-dlp, then try again.",
    audioOnly: "Audio only",
    fileNameHead: "Save as",
    download: "Download",
    cancel: "Cancel",
    original: "Original",
  },
  tr: {
    subtitle: "Ücretsiz İnternet İndirme Yöneticisi",
    checking: "FIDM kontrol ediliyor…",
    interceptTitle: "Tarayıcı indirmelerini devral",
    interceptHint: "İndirdiğin dosyalar tarayıcı yerine FIDM’de açılır.",
    buttonTitle: "Videolarda düğmeyi göster",
    buttonHint: "Videonun sağ üst köşesinde “FIDM ile indir” düğmesi.",
    languageTitle: "Dil",
    openFidm: "FIDM’i Aç",
    opening: "FIDM açılıyor…",
    openFailed: "FIDM açılamadı.",
    noWorker: "Eklentinin arka plan işleminden yanıt gelmedi.",
    connected: "FIDM {version} sürümüne bağlı.",
    versionMismatch: "Sürümler farklı: eklenti {extension}, FIDM {app}. FIDM’i kapatıp yenisini aç, chrome://extensions sayfasında FIDM’de ↻’ye bas, sonra video sayfalarını yenile (F5).",
    notRunning: "FIDM {version} kurulu ama şu an kapalı. Video düğmeleri yine çalışır: ilk indirmede FIDM birkaç saniyede kendisi açılır. Hep hazır olsun istersen FIDM’de Seçenekler’den “Windows açılınca FIDM de başlasın”ı aç.",
    noAnswer: "FIDM yanıt vermedi.",
    notInstalled: "FIDM’in tarayıcı bağlantısı kurulu değil. FIDM’de Tarayıcı → Kur / Onar’a tıkla, sonra tarayıcıyı yeniden başlat.",
    forbidden: "Bu eklenti FIDM’in güvendiği eklenti değil. FIDM’in Tarayıcı sayfasının açtığı eklenti klasörünü yükle.",
    exited: "FIDM’in yardımcı programı beklenmedik şekilde kapandı. Ayrıntılar FIDM veri klasöründeki native-host.log dosyasında.",
    appNotRunning: "FIDM başlatılamadı. FIDM’i bir kez kendin aç, sonra tekrar dene.",
    menuTitle: "FIDM ile indir",
    videoButton: "FIDM ile indir",
    videoButtonTitle: "Bu videoyu FIDM ile indir",
    chooseVersion: "Kalite seç",
    playingNow: "Şu an oynatılan",
    playingNowSuffix: "şu an oynatılan",
    otherSource: "Diğer kaynak",
    sent: "FIDM’e gönderildi",
    reload: "FIDM eklentisi güncellendi. Sayfayı yenileyip tekrar dene.",
    noAddress: "Bu videonun FIDM’in indirebileceği bir adresi yok.",
    loadingQualities: "Videonun kaliteleri okunuyor…",
    protected: "Bu video korumalı (DRM). FIDM korumalı videoları indirmez.",
    live: "Bu bir canlı yayın. Canlı yayınlar henüz indirilemiyor.",
    noStreamYet: "FIDM bu videonun akışını bulamadı. Sayfayı yenile (F5), videoyu birkaç saniye oynat, sonra tekrar dene.",
    youtubeFailed: "FIDM bu YouTube videosunu okuyamadı ({reason}). FIDM’de Seçenekler → Gelişmiş → yt-dlp’yi güncelle’ye bas, sonra tekrar dene.",
    audioOnly: "Sadece ses",
    fileNameHead: "Farklı kaydet",
    download: "İndir",
    cancel: "Vazgeç",
    original: "Orijinal",
  },
};

var FIDM_LANGUAGES = { en: "English", tr: "Türkçe" };

function fidmText(language, key, values) {
  var table = FIDM_STRINGS[language] || FIDM_STRINGS.en;
  var text = table[key] || FIDM_STRINGS.en[key] || key;
  if (values) {
    Object.keys(values).forEach(function (name) { text = text.split("{" + name + "}").join(values[name]); });
  }
  return text;
}
