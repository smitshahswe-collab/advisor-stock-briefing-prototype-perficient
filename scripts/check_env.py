"""Pre-interview environment check: key, LLM tool call, embeddings, vector DB, local fallback."""
import os, sys, time, warnings
from dotenv import load_dotenv

warnings.filterwarnings("ignore")
load_dotenv()
ok = True

def step(name, fn, required=True):
    global ok
    t = time.time()
    try:
        detail = fn()
        print(f"  PASS  {name} ({time.time()-t:.1f}s) {detail or ''}")
        return True
    except Exception as e:
        if required:
            ok = False
        print(f"  {'FAIL' if required else 'WARN'}  {name}: {type(e).__name__}: {str(e)[:200]}")
        return False

key = os.getenv("GOOGLE_API_KEY", "")
print(f"GOOGLE_API_KEY: {'set (' + str(len(key)) + ' chars)' if key else 'MISSING - add it to .env'}")
if not key:
    sys.exit(1)

from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings

@tool
def get_weather(city: str) -> str:
    """Get the current weather for a city."""
    return f"Sunny in {city}"

def chat(model_env):
    def run():
        llm = ChatGoogleGenerativeAI(model=os.environ[model_env], max_retries=1, timeout=60)
        r = llm.invoke("Reply with exactly: pong")
        return f"[{os.environ[model_env]}] -> {r.text!r}"
    return run

def tool_call():
    llm = ChatGoogleGenerativeAI(model=os.environ["GEMINI_CHAT_MODEL"], max_retries=1, timeout=60).bind_tools([get_weather])
    r = llm.invoke("What's the weather in Chicago?")
    assert r.tool_calls, f"model did not call tool: {r.text!r}"
    return f"-> {r.tool_calls[0]['name']}({r.tool_calls[0]['args']})"

emb_holder = {}
def embeddings():
    emb = GoogleGenerativeAIEmbeddings(model=os.environ["GEMINI_EMBED_MODEL"])
    v = emb.embed_query("hello world")
    emb_holder["emb"] = emb
    return f"dim={len(v)}"

def vectordb():
    from langchain_chroma import Chroma
    db = Chroma(collection_name="envcheck", embedding_function=emb_holder["emb"])  # in-memory
    db.add_texts(["MRI requires prior authorization.", "Dental cleanings are covered twice a year."])
    hit = db.similarity_search("Is an MRI covered?", k=1)[0].page_content
    return f"top hit: {hit!r}"

def ollama_fallback():
    from langchain_ollama import ChatOllama
    m = os.getenv("OLLAMA_MODEL", "llama3.1")
    r = ChatOllama(model=m, temperature=0).bind_tools([get_weather]).invoke("What's the weather in Chicago?")
    assert r.tool_calls, "local model did not call tool"
    return f"[{m}] -> {r.tool_calls[0]['name']}({r.tool_calls[0]['args']})"

print("Checks:")
step("chat (main model)", chat("GEMINI_CHAT_MODEL"))
step("chat (fast model)", chat("GEMINI_FAST_MODEL"))
step("LLM tool call", tool_call)
step("embeddings", embeddings)
if "emb" in emb_holder:
    step("Chroma vector DB", vectordb)
step("Ollama local fallback (optional)", ollama_fallback, required=False)

import langgraph, streamlit  # noqa
print("  PASS  imports: langgraph, streamlit")
if os.getenv("LANGSMITH_API_KEY"):
    print("  INFO  LangSmith key present; tracing =", os.getenv("LANGSMITH_TRACING"))
else:
    print("  INFO  LangSmith not configured (optional)")
print("\nREADY" if ok else "\nNOT READY - see failures above")
sys.exit(0 if ok else 1)
