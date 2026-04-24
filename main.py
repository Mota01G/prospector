import asyncio
import json
import threading
import urllib.parse
import webbrowser
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

import pandas as pd
from playwright.async_api import async_playwright

MENSAGEM_TEMPLATE = """Olá, {nome}! Tudo bem?

Me chamo Gabriel, sou de BH e desenvolvo sites profissionais para negócios locais da região.

Vi o {nome} e fiquei curioso — vocês têm site ou aparecem no Google hoje?

Ajudo negócios daqui a aparecer nas primeiras posições do Google e receber mais clientes pelo celular. Posso mandar um exemplo real que fizemos pra um negócio da região?"""

NICHOS_DISPONIVEIS = [
    "salão de beleza",
    "barbearia",
    "mecânica",
    "dentista",
    "clínica",
    "restaurante",
    "pet shop",
    "academia",
    "advocacia",
    "contabilidade",
    "psicólogo",
    "fisioterapia",
    "escola de idiomas",
    "gráfica",
    "imobiliária",
    "farmácia",
    "padaria",
    "supermercado",
    "ótica",
    "escola",
    "creche",
    "construtora",
    "elétrica",
    "encanamento",
    "ar condicionado",
    "dedetização",
    "segurança eletrônica",
]


def gerar_link_whatsapp(telefone: str, nome: str) -> str:
    tel = telefone.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    if not tel.startswith("55"):
        tel = "55" + tel
    mensagem = MENSAGEM_TEMPLATE.format(nome=nome)
    return f"https://wa.me/{tel}?text={urllib.parse.quote(mensagem)}"


async def scrape_google_maps(categoria: str, regiao: str, limite: int = 20):
    resultados = []
    query = f"{categoria} em {regiao}"
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        url = f"https://www.google.com/maps/search/{urllib.parse.quote(query)}"
        await page.goto(url)
        await page.wait_for_timeout(3000)
        for _ in range(5):
            await page.keyboard.press("End")
            await page.wait_for_timeout(1500)
        cards = await page.query_selector_all('a[href*="/maps/place/"]')
        links = []
        for card in cards:
            href = await card.get_attribute("href")
            if href and href not in links:
                links.append(href)
        for link in links[:limite]:
            try:
                await page.goto(link)
                await page.wait_for_timeout(2000)
                nome_el = await page.query_selector("h1")
                nome = await nome_el.inner_text() if nome_el else "Sem nome"
                tel_el = await page.query_selector(
                    '[data-tooltip="Copiar número de telefone"]'
                )
                if not tel_el:
                    tel_el = await page.query_selector('button[data-item-id*="phone"]')
                telefone = ""
                if tel_el:
                    telefone = (
                        (await tel_el.get_attribute("aria-label") or "")
                        .replace("Telefone:", "")
                        .strip()
                    )
                if telefone:
                    resultados.append(
                        {
                            "nome": nome,
                            "telefone": telefone,
                            "categoria": categoria,
                            "link_whatsapp": gerar_link_whatsapp(telefone, nome),
                            "maps_url": link,
                        }
                    )
            except:
                continue
        await browser.close()
    return resultados


def gerar_html_resultado(df: pd.DataFrame, regiao: str) -> str:
    rows = ""
    for _, row in df.iterrows():
        rows += f"""
        <tr>
            <td>{row["nome"]}</td>
            <td><span class="badge">{row["categoria"]}</span></td>
            <td>{row["telefone"]}</td>
            <td>
                <a href="{row["maps_url"]}" target="_blank" class="btn-maps">📍 Maps</a>
                <a href="{row["link_whatsapp"]}" target="_blank" class="btn-wa">💬 WhatsApp</a>
            </td>
        </tr>"""
    return f"""
    <!DOCTYPE html><html><head><meta charset="UTF-8">
    <title>Prospectos — Síntese Studio</title>
    <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{ font-family: 'Segoe UI', sans-serif; background: #0f0f0f; color: #eee; padding: 30px; }}
        h1 {{ color: #fff; margin-bottom: 5px; }}
        .meta {{ color: #888; margin-bottom: 20px; font-size: 14px; }}
        .btn-back {{ display:inline-block; margin-bottom:20px; padding:8px 16px;
            background:#222; color:#eee; border-radius:6px; text-decoration:none; }}
        table {{ width: 100%; border-collapse: collapse; }}
        th {{ background: #1a1a1a; padding: 12px; text-align: left; color: #aaa; font-size: 13px; }}
        td {{ padding: 12px; border-bottom: 1px solid #222; font-size: 14px; }}
        tr:hover {{ background: #161616; }}
        .badge {{ background: #2a2a2a; padding: 3px 8px; border-radius: 4px;
            font-size: 12px; color: #aaa; }}
        .btn-wa {{ background: #25D366; color: white; padding: 6px 12px;
            border-radius: 5px; text-decoration: none; font-size: 13px; margin-left: 6px; }}
        .btn-maps {{ background: #4285F4; color: white; padding: 6px 12px;
            border-radius: 5px; text-decoration: none; font-size: 13px; }}
    </style></head><body>
    <a href="/" class="btn-back">← Nova busca</a>
    <h1>🔥 {len(df)} prospectos encontrados</h1>
    <p class="meta">Região: {regiao} · Gerado agora</p>
    <table>
        <thead><tr><th>Nome</th><th>Categoria</th><th>Telefone</th><th>Ação</th></tr></thead>
        <tbody>{rows}</tbody>
    </table></body></html>"""


# ─── Servidor HTTP customizado ───────────────────────────────────────────────


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass  # silencia logs

    def do_GET(self):
        if self.path == "/" or self.path == "/index.html":
            self.send_response(200)
            self.send_header("Content-type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(Path("static/index.html").read_bytes())
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if self.path == "/scrape":
            length = int(self.headers["Content-Length"])
            body = json.loads(self.rfile.read(length))
            regiao = body.get("regiao", "")
            categorias = body.get("categorias", [])
            limite = int(body.get("limite", 20))

            async def run():
                todos = []
                for cat in categorias:
                    res = await scrape_google_maps(cat, regiao, limite)
                    todos.extend(res)
                df = pd.DataFrame(todos).drop_duplicates(subset=["telefone"])
                df.to_csv("prospectos_resultado.csv", index=False)
                html = gerar_html_resultado(df, regiao)
                with open("prospectos_resultado.html", "w", encoding="utf-8") as f:
                    f.write(html)
                return html

            html = asyncio.run(run())
            encoded = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)


def iniciar():
    Path("static").mkdir(exist_ok=True)
    port = 5000
    server = HTTPServer(("localhost", port), Handler)
    url = f"http://localhost:{port}"
    print(f"✅ Síntese Scrapper rodando em {url}")
    threading.Timer(1, lambda: webbrowser.open(url)).start()
    server.serve_forever()


if __name__ == "__main__":
    iniciar()
