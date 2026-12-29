# Perevodyt

[Русский](#ru) · [English](#en) · [Español](#es) · [Português](#pt) · [हिन्दी](#hi) · [日本語](#ja) · [简体中文](#zh)

**0.1.0** · Windows x64 · Chrome 120+ · Русская озвучка YouTube / Russian voice-over for YouTube

---

<a name="ru"></a>

## Русский

Perevodyt создаёт русскую закадровую озвучку для видео на YouTube. Поставьте ролик на паузу и запустите перевод в плеере. Когда дорожка будет готова, вы сами начнёте просмотр. Громкость оригинала и озвучки можно настроить отдельно.

Расширение Chrome работает вместе с локальной службой Windows. Whisper large-v3 распознаёт речь, Qwen3 8B в Ollama переводит текст, Silero синтезирует голос. Все три этапа выполняются на вашем компьютере. Интернет нужен для загрузки программы, моделей и видео. Интерфейс и озвучка пока только на русском языке.

> **Прототип 0.1.0.** В репозитории есть исходный код, расширение Chrome и скрипты для Windows. `Install.cmd` загружает модели отдельно. Для скачивания звука с YouTube может потребоваться вход.

Скачайте [ZIP с исходным кодом](https://github.com/Senilekil/perevodyt/archive/refs/heads/main.zip) и распакуйте архив целиком в постоянную папку, доступную для записи. Откройте папку, в которой находятся `Install.cmd` и `extension`. [Подробное руководство для Windows](GUIDE.ru.md).

### Установка и запуск

Понадобятся Windows x64, Chrome 120 или новее и около 25 ГБ свободного места. Для ускорения рекомендуется видеокарта NVIDIA с поддержкой CUDA.

1. В папке проекта запустите `Install.cmd`. Установщик загрузит модели и при необходимости установит Python 3.12 x64, Deno и Ollama через WinGet.
2. Запустите `Check.cmd` и прослушайте `data\check\check.m4a`. Так можно проверить озвучку без YouTube.
3. В отдельном профиле Chrome откройте `chrome://extensions`. Включите **Режим разработчика**, нажмите **Загрузить распакованное расширение** и выберите папку `extension`.
4. Запустите `Start.cmd`. Дождитесь запуска службы на `127.0.0.1:17849` и оставьте окно открытым. Если при первой установке порт `17849` занят, эта копия автоматически использует `17850` и отдельную Ollama на `11435`.
5. Откройте или обновите страницу видео на YouTube. Поставьте ролик на паузу и нажмите **Перевести** в плеере.
6. Когда появится **Готово**, нажмите ▶. При повторном просмотре выберите **Включить перевод**, чтобы использовать сохранённую дорожку.
7. Для остановки службы запустите `Stop.cmd`. Сначала завершите или отмените активные задания.

**Если YouTube требует входа.** Загрузчик yt-dlp в Perevodyt не использует файлы cookie из Chrome. Если видео воспроизводится в браузере, но звук не загружается, можно использовать разрешённую локальную копию с тем же монтажом и длительностью. Например, сохраните файл WebM как `data\input\VIDEO_ID.webm`, заменив `VIDEO_ID` значением параметра `v` из адреса видео с точным соблюдением регистра. Затем повторите перевод.

**Локальные данные.** Файлы в `data` могут содержать звук, расшифровки и переводы. Не публикуйте эту папку и не прикладывайте её к сообщениям об ошибках.

**Лицензия.** Исходный код Perevodyt распространяется по [GNU GPL версии 3](LICENSE) (`GPL-3.0-only`). Для сторонних компонентов и моделей действуют [отдельные условия](THIRD_PARTY.md). Лицензия Silero для `v5_6_ru` ограничивает коммерческое использование.

[↑ К языкам](#perevodyt)

---

<a name="en"></a>

## English

Perevodyt creates a **Russian voice-over** for YouTube videos. Pause a video and start the translation in the player. Once the full track is ready, press play when you want to watch. You can adjust the original audio and the voice-over separately.

The Chrome extension connects to a local Windows service. Whisper large-v3 transcribes speech, Qwen3 8B runs in Ollama to translate the text, and Silero generates the voice-over. All three steps run on your PC. You need internet access to download the software, models and videos. The interface and voice-over are currently available only in Russian.

> **Prototype 0.1.0.** This repository includes the source code, Chrome extension and Windows scripts. `Install.cmd` downloads the models separately. YouTube may require sign-in before it serves the audio.

Download the [source ZIP](https://github.com/Senilekil/perevodyt/archive/refs/heads/main.zip) and extract the entire archive to a permanent folder you can write to. Open the folder containing `Install.cmd` and `extension`.

### Setup and first run

You need Windows x64, Chrome 120 or later and about 25 GB of free disk space. An NVIDIA GPU with CUDA support is recommended for faster processing.

1. Run `Install.cmd` from the project folder. It downloads the models and uses WinGet to install Python 3.12 x64, Deno and Ollama if needed.
2. Run `Check.cmd` and play `data\check\check.m4a` to test voice generation without YouTube.
3. In a separate Chrome profile, open `chrome://extensions`. Turn on **Developer mode**, click **Load unpacked** and select the `extension` folder.
4. Run `Start.cmd`. Wait for the service to start on `127.0.0.1:17849` and leave the window open. If port `17849` is in use during a fresh install, this copy automatically uses `17850` and a separate Ollama server on `11435`.
5. Open or reload a YouTube video, pause it and click **Перевести** (Translate) in the player.
6. When you see **Готово** (Ready), press ▶. On your next visit, click **Включить перевод** (Enable voice-over) to reuse the cached track.
7. Finish or cancel active jobs, then run `Stop.cmd` to stop the service.

**If YouTube asks you to sign in.** Perevodyt runs yt-dlp without Chrome cookies. If the video plays in your browser but the audio download fails, you can use a local copy you have permission to process. It must match the original cut and duration. For example, save a WebM file as `data\input\VIDEO_ID.webm`, replacing `VIDEO_ID` with the exact, case-sensitive value of the `v` parameter in the video URL. Then retry the translation.

**Local data.** The `data` folder may contain audio, transcripts and translations. Keep it private and out of bug reports.

**License.** Perevodyt source code is licensed under the [GNU GPL version 3 only](LICENSE) (`GPL-3.0-only`). Third-party software and models have [separate terms](THIRD_PARTY.md). The Silero `v5_6_ru` license restricts commercial use.

[↑ Languages](#perevodyt)

---

<a name="es"></a>

## Español

Perevodyt genera una **voz en off en ruso** para vídeos de YouTube. Pon el vídeo en pausa e inicia la traducción desde el reproductor. Cuando la pista esté lista, puedes iniciar la reproducción cuando quieras. Puedes ajustar por separado el volumen del audio original y el de la voz en off.

La extensión de Chrome se conecta a un servicio local de Windows. Whisper large-v3 transcribe el audio, Qwen3 8B traduce el texto en Ollama y Silero genera la voz. Los tres pasos se ejecutan en tu equipo. Necesitas conexión a internet para descargar el programa, los modelos y los vídeos. Por ahora, la interfaz y la voz en off solo están disponibles en ruso.

> **Prototipo 0.1.0.** El repositorio incluye el código fuente, la extensión de Chrome y los scripts para Windows. `Install.cmd` descarga los modelos por separado. YouTube puede pedirte que inicies sesión para descargar el audio.

Descarga el [ZIP con el código fuente](https://github.com/Senilekil/perevodyt/archive/refs/heads/main.zip) y extrae todo su contenido en una carpeta permanente en la que puedas escribir. Abre la carpeta que contiene `Install.cmd` y `extension`.

### Instalación y primer uso

Necesitas Windows x64, Chrome 120 o posterior y unos 25 GB de espacio libre. Se recomienda una tarjeta gráfica NVIDIA compatible con CUDA para acelerar el procesamiento.

1. Ejecuta `Install.cmd` desde la carpeta del proyecto. El instalador descarga los modelos y, si hace falta, instala Python 3.12 x64, Deno y Ollama mediante WinGet.
2. Ejecuta `Check.cmd` y escucha `data\check\check.m4a` para comprobar la síntesis de voz sin usar YouTube.
3. En un perfil de Chrome independiente, abre `chrome://extensions`. Activa el **Modo de desarrollador**, pulsa **Cargar descomprimida** y selecciona la carpeta `extension`.
4. Ejecuta `Start.cmd`. Espera a que se inicie el servicio en `127.0.0.1:17849` y deja la ventana abierta. Si el puerto `17849` está ocupado durante una instalación nueva, esta copia usa automáticamente el `17850` y su propio servidor de Ollama en el `11435`.
5. Abre o recarga un vídeo de YouTube, ponlo en pausa y pulsa **Перевести** (Traducir) en el reproductor.
6. Cuando aparezca **Готово** (Listo), pulsa ▶. Si vuelves a abrir el vídeo, pulsa **Включить перевод** (Activar la traducción) para reutilizar la pista guardada.
7. Espera a que terminen las tareas activas o cancélalas. Después, ejecuta `Stop.cmd` para detener el servicio.

**Si YouTube te pide que inicies sesión.** Perevodyt ejecuta yt-dlp sin usar las cookies de Chrome. Si el vídeo se reproduce en el navegador pero falla la descarga del audio, puedes usar una copia local que tengas permiso para procesar. Debe tener el mismo montaje y la misma duración. Por ejemplo, guarda un archivo WebM como `data\input\VIDEO_ID.webm`. Sustituye `VIDEO_ID` por el valor del parámetro `v` de la URL del vídeo, respetando las mayúsculas y minúsculas. Vuelve a iniciar la traducción.

**Datos locales.** La carpeta `data` puede contener audio, transcripciones y traducciones. Mantenla en privado y no la adjuntes a los informes de errores.

**Licencia.** El código fuente de Perevodyt se distribuye bajo la [GNU GPL, solo la versión 3](LICENSE) (`GPL-3.0-only`). Los programas y modelos de terceros tienen [sus propias condiciones](THIRD_PARTY.md). La licencia de Silero `v5_6_ru` restringe el uso comercial.

[↑ Idiomas](#perevodyt)

---

<a name="pt"></a>

## Português

O Perevodyt cria uma **narração em russo** para vídeos do YouTube. Pause o vídeo e inicie a tradução no próprio player. Quando a faixa estiver pronta, você pode iniciar a reprodução quando quiser. É possível ajustar separadamente o volume do áudio original e o da narração.

A extensão do Chrome se conecta a um serviço local do Windows. O Whisper large-v3 transcreve a fala, o Qwen3 8B traduz o texto pelo Ollama e o Silero gera a narração. As três etapas são executadas no seu computador. A conexão com a internet é necessária para baixar o programa, os modelos e os vídeos. Por enquanto, a interface e a narração estão disponíveis apenas em russo.

> **Protótipo 0.1.0.** Este repositório inclui o código-fonte, a extensão do Chrome e os scripts para Windows. O `Install.cmd` baixa os modelos separadamente. O YouTube pode exigir login para baixar o áudio.

Baixe o [ZIP com o código-fonte](https://github.com/Senilekil/perevodyt/archive/refs/heads/main.zip) e extraia todo o conteúdo em uma pasta permanente com permissão de gravação. Abra a pasta que contém `Install.cmd` e `extension`.

### Instalação e primeiro uso

Você precisa do Windows x64, do Chrome 120 ou mais recente e de cerca de 25 GB de espaço livre. Para acelerar o processamento, recomendamos uma placa de vídeo NVIDIA compatível com CUDA.

1. Na pasta do projeto, execute `Install.cmd`. O instalador baixa os modelos e usa o WinGet para instalar o Python 3.12 x64, o Deno e o Ollama, se necessário.
2. Execute `Check.cmd` e ouça `data\check\check.m4a` para testar a síntese de voz sem acessar o YouTube.
3. Em um perfil separado do Chrome, abra `chrome://extensions`. Ative o **Modo do desenvolvedor**, clique em **Carregar sem compactação** e selecione a pasta `extension`.
4. Execute `Start.cmd`. Aguarde o serviço iniciar em `127.0.0.1:17849` e mantenha a janela aberta. Se a porta `17849` estiver em uso na primeira instalação, esta cópia usará automaticamente a `17850` e um servidor Ollama separado na `11435`.
5. Abra ou recarregue um vídeo do YouTube, pause a reprodução e clique em **Перевести** (Traduzir) no player.
6. Quando aparecer **Готово** (Pronto), clique em ▶. Ao abrir o vídeo novamente, clique em **Включить перевод** (Ativar tradução) para reutilizar a faixa salva.
7. Aguarde a conclusão das tarefas em andamento ou cancele-as. Depois, execute `Stop.cmd` para encerrar o serviço.

**Se o YouTube pedir login.** O Perevodyt executa o yt-dlp sem usar os cookies do Chrome. Se o vídeo for reproduzido no navegador, mas o download do áudio falhar, você pode usar uma cópia local que tenha autorização para processar. A edição e a duração devem ser iguais às do original. Por exemplo, salve um arquivo WebM como `data\input\VIDEO_ID.webm`. Substitua `VIDEO_ID` pelo valor do parâmetro `v` da URL do vídeo, respeitando as letras maiúsculas e minúsculas. Tente traduzir novamente.

**Dados locais.** A pasta `data` pode conter áudio, transcrições e traduções. Mantenha essa pasta privada e não a anexe a relatórios de erros.

**Licença.** O código-fonte do Perevodyt é distribuído sob a [GNU GPL, somente versão 3](LICENSE) (`GPL-3.0-only`). Os programas e modelos de terceiros têm [termos próprios](THIRD_PARTY.md). A licença do Silero `v5_6_ru` restringe o uso comercial.

[↑ Idiomas](#perevodyt)

---

<a name="hi"></a>

## हिन्दी

Perevodyt YouTube वीडियो के लिए **रूसी में वॉइसओवर** तैयार करता है। वीडियो रोकें और प्लेयर से अनुवाद शुरू करें। पूरा वॉइसओवर तैयार होने पर अपनी सुविधा से वीडियो चलाएँ। मूल आवाज़ और वॉइसओवर का वॉल्यूम अलग-अलग बदल सकते हैं।

Chrome का यह एक्सटेंशन Windows पर चलने वाली एक स्थानीय सेवा से जुड़ता है। Whisper large-v3 बोली गई बातों को टेक्स्ट में बदलता है, Ollama में Qwen3 8B उसका अनुवाद करता है और Silero रूसी आवाज़ तैयार करता है। तीनों काम आपके कंप्यूटर पर होते हैं। सॉफ़्टवेयर, मॉडल और वीडियो डाउनलोड करने के लिए इंटरनेट चाहिए। फ़िलहाल इंटरफ़ेस और वॉइसओवर सिर्फ़ रूसी में उपलब्ध हैं।

> **प्रोटोटाइप 0.1.0।** इस रिपॉज़िटरी में सोर्स कोड, Chrome एक्सटेंशन और Windows के लिए स्क्रिप्ट शामिल हैं। `Install.cmd` मॉडल अलग से डाउनलोड करता है। ऑडियो डाउनलोड करने के लिए YouTube साइन इन करने को कह सकता है।

[सोर्स कोड की ZIP फ़ाइल](https://github.com/Senilekil/perevodyt/archive/refs/heads/main.zip) डाउनलोड करें। पूरी फ़ाइल को ऐसे स्थायी फ़ोल्डर में अनज़िप करें जहाँ आप फ़ाइलें सहेज सकें। वह फ़ोल्डर खोलें जिसमें `Install.cmd` और `extension` हैं।

### इंस्टॉल और इस्तेमाल कैसे करें

आपको Windows x64, Chrome 120 या इसके बाद के संस्करण और डिस्क पर लगभग 25 GB खाली जगह की ज़रूरत होगी। तेज़ प्रोसेसिंग के लिए CUDA का समर्थन करने वाला NVIDIA ग्राफ़िक्स कार्ड बेहतर रहेगा।

1. प्रोजेक्ट फ़ोल्डर में `Install.cmd` चलाएँ। यह मॉडल डाउनलोड करता है और ज़रूरत पड़ने पर WinGet के ज़रिए Python 3.12 x64, Deno और Ollama इंस्टॉल करता है।
2. `Check.cmd` चलाएँ और `data\check\check.m4a` सुनें। इससे YouTube खोले बिना आवाज़ की जाँच हो जाएगी।
3. Chrome की एक अलग प्रोफ़ाइल में `chrome://extensions` खोलें। **Developer mode** (डेवलपर मोड) चालू करें। **Load unpacked** पर क्लिक करके `extension` फ़ोल्डर चुनें।
4. `Start.cmd` चलाएँ। सेवा के `127.0.0.1:17849` पर शुरू होने का इंतज़ार करें और विंडो खुली रखें। पहली बार इंस्टॉल करते समय अगर पोर्ट `17849` व्यस्त है, तो यह कॉपी अपने आप पोर्ट `17850` और पोर्ट `11435` पर एक अलग Ollama सर्वर का इस्तेमाल करेगी।
5. YouTube वीडियो खोलें या पेज रीफ़्रेश करें। वीडियो रोकें और प्लेयर में **Перевести** (अनुवाद करें) दबाएँ।
6. **Готово** (तैयार है) दिखाई देने पर ▶ दबाएँ। दोबारा देखने के लिए **Включить перевод** (अनुवाद चालू करें) दबाएँ। इससे पहले से सहेजा गया वॉइसओवर चुना जाएगा।
7. चल रहे काम पूरे होने दें या उन्हें रद्द करें। फिर सेवा बंद करने के लिए `Stop.cmd` चलाएँ।

**अगर YouTube साइन इन करने को कहे।** Perevodyt में yt-dlp, Chrome की कुकीज़ का इस्तेमाल नहीं करता। अगर वीडियो ब्राउज़र में चलता है लेकिन ऑडियो डाउनलोड नहीं होता, तो आप ऐसी स्थानीय कॉपी इस्तेमाल कर सकते हैं जिसे प्रोसेस करने की आपको अनुमति है। उसकी अवधि और संपादन मूल वीडियो जैसे ही होने चाहिए। उदाहरण के लिए, WebM फ़ाइल को `data\input\VIDEO_ID.webm` नाम से सहेजें। `VIDEO_ID` की जगह वीडियो के URL में दिए गए `v` पैरामीटर का मान लिखें। बड़े और छोटे अक्षर ज्यों के त्यों रखें। फिर अनुवाद दोबारा शुरू करें।

**स्थानीय डेटा।** `data` फ़ोल्डर में ऑडियो, बातचीत का टेक्स्ट और अनुवाद हो सकते हैं। इसे निजी रखें और बग रिपोर्ट के साथ साझा न करें।

**लाइसेंस।** Perevodyt का सोर्स कोड [GNU GPL के केवल संस्करण 3](LICENSE) (`GPL-3.0-only`) के तहत उपलब्ध है। अन्य सॉफ़्टवेयर और मॉडल की [शर्तें अलग हैं](THIRD_PARTY.md)। Silero के `v5_6_ru` लाइसेंस में व्यावसायिक उपयोग पर पाबंदी है।

[↑ भाषाएँ](#perevodyt)

---

<a name="ja"></a>

## 日本語

Perevodyt は、YouTube 動画に**ロシア語のナレーション**を追加します。動画を一時停止し、プレーヤーから翻訳を開始してください。動画全体の音声が完成したら、好きなタイミングで再生できます。原音とナレーションの音量は個別に調整できます。

Chrome 拡張機能が Windows 上のローカルサービスに接続します。Whisper large-v3 で文字起こしを行い、Ollama 上の Qwen3 8B で翻訳し、Silero で音声を合成します。これらの処理はすべてお使いの PC 上で行われます。ソフトウェア、モデル、動画のダウンロードにはインターネット接続が必要です。現在、操作画面とナレーションの言語はロシア語のみです。

> **試作版 0.1.0**　このリポジトリにはソースコード、Chrome 拡張機能、Windows 用スクリプトが含まれています。モデルは `Install.cmd` が別途ダウンロードします。音声の取得時に YouTube からログインを求められることがあります。

[ソースコードの ZIP ファイル](https://github.com/Senilekil/perevodyt/archive/refs/heads/main.zip)をダウンロードし、書き込み可能な常用フォルダーにすべて展開します。`Install.cmd` と `extension` が入っているフォルダーを開いてください。

### インストールと使い方

Windows x64、Chrome 120 以降、約 25 GB の空きディスク容量が必要です。処理の高速化には CUDA 対応の NVIDIA GPU を推奨します。

1. プロジェクトのフォルダーで `Install.cmd` を実行します。モデルのダウンロードに加え、必要に応じて WinGet で Python 3.12 x64、Deno、Ollama がインストールされます。
2. `Check.cmd` を実行し、`data\check\check.m4a` を再生します。YouTube を開かずに合成音声を確認できます。
3. Chrome の専用プロファイルで `chrome://extensions` を開きます。**デベロッパー モード**を有効にし、**パッケージ化されていない拡張機能を読み込む**をクリックして `extension` フォルダーを選択します。
4. `Start.cmd` を実行し、`127.0.0.1:17849` でサービスが起動するまで待ちます。使用中はウィンドウを開いたままにしてください。初回インストール時にポート `17849` が使用中の場合、このコピーは自動的に `17850` を使い、専用の Ollama サーバーを `11435` で起動します。
5. YouTube の動画ページを開くか再読み込みし、動画を一時停止します。プレーヤー内の **Перевести**（翻訳する）をクリックします。
6. **Готово**（準備完了）と表示されたら、▶ を押します。次回は **Включить перевод**（翻訳音声を有効にする）をクリックすると、保存済みの音声を利用できます。
7. 処理中のジョブが完了するのを待つか、キャンセルしてから、`Stop.cmd` を実行してサービスを停止します。

**YouTube でログインを求められる場合**　Perevodyt では、yt-dlp は Chrome の Cookie を使用しません。ブラウザで動画を再生できても音声のダウンロードに失敗する場合は、利用許可のあるローカルコピーを使えます。再生時間と編集内容が元の動画と一致するものを用意してください。例えば WebM ファイルなら `data\input\VIDEO_ID.webm` として保存します。`VIDEO_ID` は動画 URL の `v` パラメーターの値に置き換えます。大文字と小文字を区別して入力し、もう一度翻訳を開始してください。

**ローカルデータ**　`data` フォルダーには音声、文字起こし、翻訳が保存されることがあります。公開したり、不具合報告に添付したりしないでください。

**ライセンス**　Perevodyt のソースコードには [GNU GPL バージョン 3 のみ](LICENSE)（`GPL-3.0-only`）が適用されます。外部ソフトウェアとモデルには[個別の利用条件](THIRD_PARTY.md)があります。Silero の `v5_6_ru` には商用利用の制限があります。

[↑ 言語一覧](#perevodyt)

---

<a name="zh"></a>

## 简体中文

Perevodyt 可以为 YouTube 视频生成**俄语配音**。暂停视频，在播放器中启动翻译。整段配音生成后，由你决定何时开始播放。原声和配音的音量可以分别调节。

Chrome 扩展程序连接到 Windows 本地服务，使用 Whisper large-v3 识别语音，通过 Ollama 运行 Qwen3 8B 翻译文本，再由 Silero 合成语音。这三个步骤都在你的电脑上完成。下载软件、模型和视频时需要联网。目前，界面和配音仅支持俄语。

> **原型版本 0.1.0**　本仓库提供源代码、Chrome 扩展程序和 Windows 脚本。`Install.cmd` 会单独下载模型。下载音频时，YouTube 可能要求登录。

下载[源代码 ZIP 压缩包](https://github.com/Senilekil/perevodyt/archive/refs/heads/main.zip)，将全部内容解压到一个有写入权限、可长期使用的文件夹中。打开包含 `Install.cmd` 和 `extension` 的文件夹。

### 安装与使用

需要 Windows x64、Chrome 120 或更高版本，以及约 25 GB 的可用磁盘空间。建议使用支持 CUDA 的 NVIDIA 显卡来加快处理速度。

1. 在项目文件夹中运行 `Install.cmd`。安装程序会下载模型，并根据需要通过 WinGet 安装 Python 3.12 x64、Deno 和 Ollama。
2. 运行 `Check.cmd`，然后播放 `data\check\check.m4a`。无需打开 YouTube 即可检查合成语音。
3. 在 Chrome 中使用单独的浏览器配置文件，打开 `chrome://extensions`。启用**开发者模式**，点击**加载已解压的扩展程序**，选择 `extension` 文件夹。
4. 运行 `Start.cmd`，等待本地服务在 `127.0.0.1:17849` 启动。使用期间请保持窗口打开。如果首次安装时端口 `17849` 已被占用，此副本会自动改用 `17850`，并在端口 `11435` 上启动独立的 Ollama 服务。
5. 打开或刷新 YouTube 视频页面，暂停视频，然后点击播放器中的 **Перевести**（翻译）。
6. 显示 **Готово**（已就绪）后，点击 ▶ 开始播放。下次打开同一视频时，点击 **Включить перевод**（启用翻译）即可使用缓存的配音。
7. 等待当前任务完成或取消任务，然后运行 `Stop.cmd` 停止服务。

**如果 YouTube 要求登录**　Perevodyt 使用 yt-dlp 下载音频时不会读取 Chrome 的 Cookie。如果浏览器可以播放视频，但音频下载失败，可以使用你有权处理的本地副本。副本的时长和剪辑内容必须与原视频一致。例如，将 WebM 文件保存为 `data\input\VIDEO_ID.webm`。请将 `VIDEO_ID` 替换为视频网址中 `v` 参数的值，注意区分大小写，然后重新启动翻译。

**本地数据**　`data` 文件夹可能包含音频、转录文本和译文。请勿公开此文件夹，也不要将其附在问题报告中。

**许可证**　Perevodyt 源代码采用 [GNU GPL 第 3 版](LICENSE)（仅限此版本，`GPL-3.0-only`）。第三方软件和模型适用[各自的条款](THIRD_PARTY.md)。Silero 的 `v5_6_ru` 许可证限制商业用途。

[↑ 语言选择](#perevodyt)
