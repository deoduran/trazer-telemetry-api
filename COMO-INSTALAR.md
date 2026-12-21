# Como baixar e rodar — Tracker Telemetry API

Qualquer pessoa roda este projeto no próprio computador, sem conta em nada.
Só precisa de Python 3.10 ou mais novo instalado (https://www.python.org/downloads/).
No Windows, marque a opção "Add python.exe to PATH" durante a instalação do Python.

## Jeito fácil (recomendado)

1. Baixe o arquivo ZIP do projeto (botão verde **Code** → **Download ZIP** no GitHub,
   ou o ZIP pronto na aba **Releases**).
2. Extraia o ZIP em qualquer pasta.
3. Dentro da pasta extraída:
   - **Windows:** dê dois cliques em `iniciar.bat`.
   - **Linux/macOS:** rode `./iniciar.sh` no terminal.
4. Na primeira vez ele prepara o ambiente e instala a única dependência (Flask),
   o que leva cerca de um minuto. Depois o navegador abre sozinho em
   http://127.0.0.1:5000. Para encerrar, feche a janela (Windows) ou Ctrl+C.

Os dados de exemplo são criados automaticamente na primeira execução.
Todos os dados são fictícios.

## Jeito manual (terminal)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |   Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
flask --app app run
```

Abra http://127.0.0.1:5000.

## Testes

```bash
python -m unittest discover -s tests -v
```
