# Put it online with Vercel

1. **Database:** create a PostgreSQL database that supports `pgvector`, for example on [Neon](https://neon.tech). Copy the **pooled** connection string. The app creates its own tables.
2. **Vercel:** choose *Add New > Project* and import this GitHub repository. Vercel finds `app/main.py` by itself.
3. **Settings:** add these environment variables before you deploy:

   | Name | Value |
   |---|---|
   | `OPENAI_API_KEY` | your key |
   | `DATABASE_URL` | the pooled connection string |
   | `APP_PASSWORD` | a long team password (at least 12 characters) |

   Optional, to show your company on the page: `BRAND_NAME`, `BRAND_LOGO` (an `https://` address, or a small image as `data:image/png;base64,...`) and `BRAND_COLOR` (for example `#0b4f9e`).
4. **Deploy**, open the link and log in.
5. **OpenAI:** set a monthly budget in your OpenAI account. The app also has daily limits (`MAX_DOCUMENTS_PER_DAY`, `MAX_CHECKLISTS_PER_DAY`, `MAX_QUESTIONS_PER_DAY`).

## Vercel limits this app is built for

| Limit | What the app does |
|---|---|
| Requests up to 4.5 MB | The browser sends files in 4 MB parts, up to 25 MB in total |
| No memory between requests | Everything is saved in PostgreSQL |
| 300 seconds per request | A 1,000-page upload took about 12 seconds and its checklist about 75 seconds on a PC |
