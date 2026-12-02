"""Host the original Frostline frontend with a Streamlit-to-Python API bridge."""
import importlib.util
import sys
from pathlib import Path
from urllib.parse import urlparse, parse_qs

import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="Frostline", page_icon="❄️", layout="wide")
st.markdown("""<style>
[data-testid="stHeader"],[data-testid="stToolbar"]{display:none}
.block-container{padding:0;max-width:100%}
iframe{display:block;width:100%;height:100dvh!important;border:0}
[data-testid="stMain"]{overflow:hidden}
.block-container{height:100dvh;overflow:hidden}
[data-testid="stAppViewContainer"]{background:#090a0c}
</style>""", unsafe_allow_html=True)


@st.cache_resource
def backend():
    # Device material is supplied by the hosting secret store, never by Git.
    names = {"DEVICE_CERT": "device.pem.crt", "DEVICE_KEY": "private.pem.key",
             "DEVICE_CA": "AmazonRootCA1.pem"}
    for secret, filename in names.items():
        value = st.secrets.get(secret)
        if value:
            destination = ROOT / "certs" / filename
            destination.parent.mkdir(exist_ok=True)
            destination.write_text(value)
            destination.chmod(0o600)
    spec = importlib.util.spec_from_file_location("frostline_backend", ROOT / "frontend/server.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


api = backend()
frontend = components.declare_component("frostline", path=str(ROOT / "frontend/streamlit_component"))


def dispatch(request):
    path = urlparse(request["path"])
    if path.path == "shipments":
        return {"items": api.shipments(), "fetched_at": api.time.time()*1000, "region": api.REGION}
    if path.path == "history":
        return {"items": api.cached("history", api.history)}
    if path.path == "trend":
        shipment = parse_qs(path.query).get("shipment", [""])[0]
        if not api.ID.fullmatch(shipment):
            raise ValueError("Invalid shipment ID")
        rows = api.cached("trend:"+shipment, lambda: api.athena(
            f"SELECT ts,temp_c,humidity FROM coldchain.readings WHERE shipment_id = '{shipment}' ORDER BY ts"), 30)
        return {"items": [{k:float(v) for k,v in row.items()} for row in rows]}
    if path.path == "simulation":
        return api.simulation_state()
    if path.path == "simulation/start":
        return api.start_simulation(request["body"])
    if path.path == "simulation/stop":
        with api.LOCK:
            process = api.SIM["process"]
            if process and process.poll() is None:
                process.terminate()
        return api.simulation_state()
    raise ValueError("Unknown operation")


request = frontend(response=st.session_state.get("response"), key="frostline")
if request and request.get("id") != st.session_state.get("handled"):
    try:
        response = {"id": request["id"], "status": 200, "body": dispatch(request)}
    except Exception as exc:
        response = {"id": request["id"], "status": 400, "body": {"error": str(exc)}}
    st.session_state.response = response
    st.session_state.handled = request["id"]
    st.rerun()
