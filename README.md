# مِشهد — استوديو إنتاج الإعلانات بالذكاء الاصطناعي

يتكون المشروع من جزأين متكاملين:
1. **الخادم الخلفي (`ad-studio`)**: FastAPI + FFmpeg + Edge-TTS + موجّه تبديل تلقائي بين المحركات (`ElevenLabs`, `Gemini`, `OpenAI`, `Groq`, `Pexels`, `Pixabay`, `Cinema Motion`).
2. **تطبيق أندرويد APK (`mashhad_app`)**: تطبيق Flutter أصلي باللغة العربية (RTL) بتصميم Obsidian & Champagne Gold يتصل بالخادم الخلفي.

---

## تشغيل الخادم محلياً
```bash
cd ad-studio
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
- **ملاحظة:** يتطلب وجود `ffmpeg` وخطوط عربية (`fonts-noto-core`).

## رفع الخادم على السحابة (باستخدام `Dockerfile` الجاهز)
- **نشر بنقرة واحدة على Render:** [Deploy to Render](https://render.com/deploy?repo=https://github.com/gebril999/mashhad-ad-studio)
- أو على **Railway** / **Fly.io** / أي **VPS** يدعم Docker.
- بعد النشر ستحصل على رابط مثل: `https://mashhad-ad-studio.onrender.com`
- افتح تطبيق **مِشهد** على هاتفك → تبويب **«الخادم»** → الصق الرابط واضغط **«اختبار وحفظ الربط»**.

## مفاتيح API الاختيارية (تُحفظ على الخادم فقط)
يمكن إضافتها عبر متغيرات البيئة أو من شاشة **«المحركات»** داخل التطبيق:
- `ELEVENLABS_API_KEY`
- `GEMINI_API_KEY`
- `OPENAI_API_KEY`
- `GROQ_API_KEY`
- `PEXELS_API_KEY`
- `PIXABAY_API_KEY`
- `KLING_API_KEY`

بدون أي مفاتيح، يعمل الاستوديو فوراً عبر البدائل المجانية (`مؤلف مِشهد المحلي` + `Microsoft Edge-TTS` + `مِشهد Cinema Motion` + `مؤلف مِشهد الموسيقي` + `FFmpeg`).
