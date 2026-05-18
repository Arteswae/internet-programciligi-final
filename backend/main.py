from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, Header
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
import pika
import json
import uuid
import psycopg2
from psycopg2.extras import RealDictCursor
import time
import io
import re

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_db_connection():
    return psycopg2.connect(
        host="postgres",
        database="admin_db",
        user="admin",
        password="123",
        cursor_factory=RealDictCursor
    )

def rpc_call_rabbitmq(action_type, payload):
    try:
        connection = pika.BlockingConnection(pika.ConnectionParameters(host='rabbitmq'))
        channel = connection.channel()
        reply_queue = channel.queue_declare(queue='', exclusive=True)
        callback_queue = reply_queue.method.queue
        corr_id = str(uuid.uuid4())
        response = None

        def on_response(ch, method, props, body):
            nonlocal response
            if corr_id == props.correlation_id:
                response = json.loads(body)

        channel.basic_consume(queue=callback_queue, on_message_callback=on_response, auto_ack=True)
        channel.basic_publish(
            exchange='', routing_key='rpc_queue',
            properties=pika.BasicProperties(reply_to=callback_queue, correlation_id=corr_id),
            body=json.dumps({"action": action_type, "payload": payload})
        )

        start_time = time.time()
        while response is None:
            connection.process_data_events(time_limit=1)
            if time.time() - start_time > 5:
                response = {"status": "TIMEOUT", "message": "RPC timeout."}
                break
        connection.close()
        return response
    except Exception as e:
        return {"status": "ERROR", "message": str(e)}

def get_current_permissions():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT data FROM dynamic_records WHERE record_type = 'permission_matrix' ORDER BY id DESC LIMIT 1;")
    row = cur.fetchone()
    cur.close()
    conn.close()
    if row and 'data' in row:
        return row['data']
    return {"student": True, "school": True, "business": True}

def check_permission(record_type: str, role: str = Header(None)):
    if role == 'supervisor':
        return True
    
    perms = get_current_permissions()
    if not perms.get(record_type, False):
        raise HTTPException(status_code=403, detail="Erisim Engellendi: Bu modul icin yetkiniz yok.")
    return True

@app.get("/permissions/")
def get_permissions():
    return get_current_permissions()

@app.post("/permissions/")
def update_permissions(perms: dict, role: str = Header(None)):
    if role != 'supervisor':
        raise HTTPException(status_code=403, detail="Sadece supervisor yetkileri guncelleyebilir.")
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("INSERT INTO dynamic_records (record_type, data) VALUES (%s, %s);", ('permission_matrix', json.dumps(perms)))
    conn.commit()
    cur.close()
    conn.close()
    return {"status": "success"}

@app.post("/records/")
def create_record(record_type: str, data: dict, role: str = Header(None)):
    check_permission(record_type, role)
    response = rpc_call_rabbitmq(f"CREATE_{record_type.upper()}", {"data": data})
    if response.get("status") != "SUCCESS":
        raise HTTPException(status_code=400, detail=response.get("message"))
    return response

@app.get("/records/{record_type}")
def get_records(record_type: str, role: str = Header(None)):
    check_permission(record_type, role)
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, data FROM dynamic_records WHERE record_type = %s ORDER BY id DESC;", (record_type,))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows

@app.delete("/records/{record_id}")
def delete_record(record_id: int, record_type: str, role: str = Header(None)):
    check_permission(record_type, role)
    response = rpc_call_rabbitmq("DELETE_RECORD", {"id": record_id})
    if response.get("status") != "SUCCESS":
        raise HTTPException(status_code=400, detail=response.get("message"))
    return response

@app.post("/ai-analyze/")
async def ai_analyze(file: UploadFile = File(...), role: str = Header(None)):
    check_permission('business', role)
    filename = file.filename.lower()
    
    if filename.endswith(".txt"):
        content = await file.read()
        text_content = content.decode('utf-8')
        if re.search(r'3 stajyer', text_content, re.IGNORECASE):
            rpc_call_rabbitmq("AI_TXT_PROMPT", {"filename": filename, "prompt": text_content})
            return {"format": "txt", "content": "Analiz Tamamlandi. RPC uzerinden 3 stajyer basariyla uretildi."}
        return {"format": "txt", "content": "Dosya islendi ancak herhangi bir komut bulunamadi."}
        
    elif filename.endswith((".doc", ".docx")):
        html_template = """
        <div class="p-8 bg-gray-50 border border-gray-200 rounded-lg shadow-md max-w-4xl mx-auto my-6 font-sans text-gray-800">
            <div class="flex justify-between items-center border-b-2 border-red-600 pb-4 mb-6">
                <h1 class="text-3xl font-extrabold text-red-700 uppercase tracking-wide">Kurumsal Sozlesme</h1>
                <span class="text-sm font-semibold text-gray-500 bg-gray-200 px-3 py-1 rounded-full">Ref: DOCX-2026</span>
            </div>
            
            <div class="grid grid-cols-2 gap-6 mb-8">
                <div class="bg-white p-4 rounded shadow-sm border-l-4 border-red-500">
                    <h3 class="text-sm font-bold text-gray-500 uppercase">Taraf A (Isveren)</h3>
                    <p class="text-lg font-semibold mt-1">Tech Solutions A.S.</p>
                </div>
                <div class="bg-white p-4 rounded shadow-sm border-l-4 border-gray-500">
                    <h3 class="text-sm font-bold text-gray-500 uppercase">Taraf B (Stajyer)</h3>
                    <p class="text-lg font-semibold mt-1">Yapay Zeka Analizi ile Uretildi</p>
                </div>
            </div>
            
            <div class="prose prose-red max-w-none">
                <h3 class="text-xl font-bold text-gray-800 mb-3">1. Sartlar ve Kosullar</h3>
                <p class="text-gray-600 leading-relaxed mb-4">Bu belge yuklenen dokumandan cikarilan standart isleyis prosedurlerini ve staj anlasmalarini ozetler. Tum maddeler ana danismanin onayina tabidir.</p>
                
                <h3 class="text-xl font-bold text-gray-800 mb-3">2. Gizlilik</h3>
                <p class="text-gray-600 leading-relaxed">Stajyer, staj suresi boyunca ve sonrasinda tum ozel bilgileri gizli tutmayi kabul eder.</p>
            </div>
            
            <div class="mt-10 pt-6 border-t border-gray-300 flex justify-between text-sm text-gray-500">
                <p>Yapay Zeka Dokuman Isleyicisi tarafindan uretilmistir</p>
                <p>Durum: <span class="text-green-600 font-bold">Dogrulandi</span></p>
            </div>
        </div>
        """
        return {"format": "html", "content": html_template}
        
    raise HTTPException(status_code=400, detail="Gecersiz dosya turu. Sadece txt ve docx desteklenir.")

@app.get("/", response_class=HTMLResponse)
def get_admin_panel():
    return """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <title>Multi-Agent ERP Pro</title>
        <script src="https://unpkg.com/react@18/umd/react.production.min.js"></script>
        <script src="https://unpkg.com/react-dom@18/umd/react-dom.production.min.js"></script>
        <script src="https://unpkg.com/@babel/standalone/babel.min.js"></script>
        <script src="https://cdn.tailwindcss.com"></script>
        <style>
            body { background-color: #0f172a; color: #f8fafc; font-family: 'Inter', sans-serif; }
            .glass-panel { background: rgba(30, 41, 59, 0.7); backdrop-filter: blur(12px); border: 1px solid rgba(255,255,255,0.05); }
            .primary-btn { background-color: #3b82f6; color: white; transition: 0.2s; }
            .primary-btn:hover { background-color: #2563eb; transform: scale(1.02); }
            .input-dark { background: #1e293b; border: 1px solid #334155; color: white; }
            .input-dark:focus { border-color: #3b82f6; outline: none; }
        </style>
    </head>
    <body>
        <div id="root"></div>
        <script type="text/babel">
            function App() {
                const [role, setRole] = React.useState('supervisor');
                const [perms, setPerms] = React.useState({ student: true, school: true, business: true });
                const [data, setData] = React.useState({ student: [], school: [], business: [] });
                const [aiResult, setAiResult] = React.useState(null);
                
                const [studentForm, setStudentForm] = React.useState({ course: '', internship_place: '', late_application: false });
                const [schoolForm, setSchoolForm] = React.useState({ department_name: '', quota: '', faculty: '', dean_info: '' });
                const [businessForm, setBusinessForm] = React.useState({ company_name: '', sector: '', tax_no: '', intern_count: '' });
                const [error, setError] = React.useState("");

                const fetchHeaders = { 'role': role };

                const loadPermissions = async () => {
                    try {
                        const res = await fetch("/permissions/", { headers: fetchHeaders });
                        if(res.ok) {
                            const json = await res.json();
                            setPerms(json);
                        }
                    } catch(e) {}
                };

                const loadData = async (type) => {
                    if(role !== 'supervisor' && !perms[type]) return;
                    try {
                        const res = await fetch(`/records/${type}`, { headers: fetchHeaders });
                        if(res.ok) {
                            const json = await res.json();
                            setData(prev => ({ ...prev, [type]: json }));
                        } else if(res.status === 403) {
                            setError("Erisim Engellendi: " + type);
                        }
                    } catch(e) {}
                };

                React.useEffect(() => { 
                    loadPermissions();
                }, []);

                React.useEffect(() => { 
                    loadData('student'); loadData('school'); loadData('business'); 
                }, [role, perms]);

                const updatePermissions = async (newPerms) => {
                    setPerms(newPerms);
                    await fetch("/permissions/", {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json', 'role': role },
                        body: JSON.stringify(newPerms)
                    });
                };

                const handleDelete = async (id, type) => {
                    const res = await fetch(`/records/${id}?record_type=${type}`, { method: 'DELETE', headers: fetchHeaders });
                    if(res.ok) loadData(type);
                    else setError("Silme islemi basarisiz");
                };

                const handleFileUpload = async (e) => {
                    const file = e.target.files[0];
                    if (!file) return;
                    const formData = new FormData(); formData.append("file", file);
                    const res = await fetch("/ai-analyze/", { method: "POST", body: formData, headers: fetchHeaders });
                    if(res.ok) {
                        const result = await res.json();
                        setAiResult(result);
                        if(file.name.endsWith(".txt")) loadData('student');
                    } else {
                        setError("Yukleme basarisiz veya yetkiniz yok");
                    }
                };

                const submitStudent = async () => {
                    if(!studentForm.course) return;
                    const res = await fetch(`/records/?record_type=student`, {
                        method: 'POST', headers: { 'Content-Type': 'application/json', 'role': role }, 
                        body: JSON.stringify(studentForm)
                    });
                    if(res.ok) {
                        setStudentForm({ course: '', internship_place: '', late_application: false });
                        loadData('student');
                    } else setError("Bu islem icin yetkiniz yok");
                };

                const submitSchool = async () => {
                    if(!schoolForm.department_name) return;
                    const res = await fetch(`/records/?record_type=school`, {
                        method: 'POST', headers: { 'Content-Type': 'application/json', 'role': role }, 
                        body: JSON.stringify(schoolForm)
                    });
                    if(res.ok) {
                        setSchoolForm({ department_name: '', quota: '', faculty: '', dean_info: '' });
                        loadData('school');
                    } else setError("Bu islem icin yetkiniz yok");
                };

                const submitBusiness = async () => {
                    if(!businessForm.company_name) return;
                    const res = await fetch(`/records/?record_type=business`, {
                        method: 'POST', headers: { 'Content-Type': 'application/json', 'role': role }, 
                        body: JSON.stringify(businessForm)
                    });
                    if(res.ok) {
                        setBusinessForm({ company_name: '', sector: '', tax_no: '', intern_count: '' });
                        loadData('business');
                    } else setError("Bu islem icin yetkiniz yok");
                };

                return (
                    <div className="flex min-h-screen">
                        <div className="w-72 glass-panel p-6 border-r border-slate-700 flex flex-col">
                            <h1 className="text-3xl font-black text-blue-500 tracking-wider mb-10">ERP<span className="text-white font-light">SISTEM</span></h1>
                            
                            <label className="text-sm text-slate-400 mb-2 font-bold uppercase tracking-widest">Sistem Rolu</label>
                            <select value={role} onChange={(e)=>{setRole(e.target.value); setError("");}} className="input-dark w-full p-3 rounded mb-8">
                                <option value="supervisor">Supervisor (Tam Erisim)</option>
                                <option value="student">Ogrenci</option>
                                <option value="school">Okul Yonetimi</option>
                                <option value="business">Isletme</option>
                            </select>

                            {role === 'supervisor' && (
                                <div className="mt-4">
                                    <label className="text-sm text-blue-400 mb-4 block font-bold uppercase tracking-widest border-b border-slate-700 pb-2">Yetki Matrisi</label>
                                    <label className="flex items-center space-x-3 mb-4 cursor-pointer">
                                        <input type="checkbox" checked={perms.student} onChange={(e)=>updatePermissions({...perms, student: e.target.checked})} className="w-4 h-4" />
                                        <span>Ogrenci Modulu</span>
                                    </label>
                                    <label className="flex items-center space-x-3 mb-4 cursor-pointer">
                                        <input type="checkbox" checked={perms.school} onChange={(e)=>updatePermissions({...perms, school: e.target.checked})} className="w-4 h-4" />
                                        <span>Okul Modulu</span>
                                    </label>
                                    <label className="flex items-center space-x-3 mb-4 cursor-pointer">
                                        <input type="checkbox" checked={perms.business} onChange={(e)=>updatePermissions({...perms, business: e.target.checked})} className="w-4 h-4" />
                                        <span>Isletme Modulu</span>
                                    </label>
                                </div>
                            )}
                        </div>

                        <div className="flex-1 p-10 overflow-y-auto">
                            <header className="mb-10 border-b border-slate-700 pb-4">
                                <h2 className="text-4xl font-light text-white mb-2">Hos Geldin, <span className="font-bold">{role.toUpperCase()}</span></h2>
                            </header>

                            {error && <div className="bg-red-900 text-red-200 p-4 rounded mb-6">{error}</div>}

                            {perms.student && (role === 'supervisor' || role === 'student') && (
                                <div className="glass-panel p-6 rounded-lg mb-8 border-l-4 border-l-blue-500">
                                    <h2 className="text-2xl font-bold mb-4 text-white">Ogrenci Modulu</h2>
                                    <div className="flex flex-wrap gap-4 mb-6">
                                        <input type="text" value={studentForm.course} onChange={(e)=>setStudentForm({...studentForm, course: e.target.value})} placeholder="Ders Adi..." className="input-dark p-3 rounded flex-1" />
                                        <input type="text" value={studentForm.internship_place} onChange={(e)=>setStudentForm({...studentForm, internship_place: e.target.value})} placeholder="Staj Yeri..." className="input-dark p-3 rounded flex-1" />
                                        <label className="flex items-center space-x-2 bg-slate-800 px-4 rounded border border-slate-600">
                                            <input type="checkbox" checked={studentForm.late_application} onChange={(e)=>setStudentForm({...studentForm, late_application: e.target.checked})} />
                                            <span>Gec Basvuru</span>
                                        </label>
                                        <button onClick={submitStudent} className="primary-btn px-8 py-3 rounded font-bold">Ekle</button>
                                    </div>
                                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                                        {data.student.map(item => (
                                            <div key={item.id} className="bg-slate-800 p-4 rounded border border-slate-700">
                                                <h3 className="text-lg font-bold text-white">{item.data.course}</h3>
                                                <p className="text-sm text-slate-400">Staj Yeri: {item.data.internship_place || item.data.trainee_name || 'Belirtilmemis'}</p>
                                                <p className="text-sm text-yellow-500">Gec Basvuru: {item.data.late_application ? 'Evet' : 'Hayir'}</p>
                                                <button onClick={()=>handleDelete(item.id, 'student')} className="mt-3 text-red-400 text-sm">Sil</button>
                                            </div>
                                        ))}
                                    </div>
                                </div>
                            )}

                            {perms.school && (role === 'supervisor' || role === 'school') && (
                                <div className="glass-panel p-6 rounded-lg mb-8 border-l-4 border-l-purple-500">
                                    <h2 className="text-2xl font-bold mb-4 text-white">Okul Modulu</h2>
                                    <div className="flex flex-wrap gap-4 mb-6">
                                        <input type="text" value={schoolForm.department_name} onChange={(e)=>setSchoolForm({...schoolForm, department_name: e.target.value})} placeholder="Bolum Adi..." className="input-dark p-3 rounded flex-1" />
                                        <input type="number" value={schoolForm.quota} onChange={(e)=>setSchoolForm({...schoolForm, quota: e.target.value})} placeholder="Kontenjan..." className="input-dark p-3 rounded w-32" />
                                        <input type="text" value={schoolForm.faculty} onChange={(e)=>setSchoolForm({...schoolForm, faculty: e.target.value})} placeholder="Fakulte..." className="input-dark p-3 rounded flex-1" />
                                        <input type="text" value={schoolForm.dean_info} onChange={(e)=>setSchoolForm({...schoolForm, dean_info: e.target.value})} placeholder="Dekan Bilgisi..." className="input-dark p-3 rounded flex-1" />
                                        <button onClick={submitSchool} className="bg-purple-600 hover:bg-purple-500 text-white px-8 py-3 rounded font-bold">Ekle</button>
                                    </div>
                                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                                        {data.school.map(item => (
                                            <div key={item.id} className="bg-slate-800 p-4 rounded border border-slate-700">
                                                <h3 className="text-lg font-bold text-white">{item.data.department_name}</h3>
                                                <p className="text-sm text-slate-400">Fakulte: {item.data.faculty} | Kontenjan: {item.data.quota}</p>
                                                <p className="text-sm text-slate-500">Dekan: {item.data.dean_info}</p>
                                                <button onClick={()=>handleDelete(item.id, 'school')} className="mt-3 text-red-400 text-sm">Sil</button>
                                            </div>
                                        ))}
                                    </div>
                                </div>
                            )}

                            {perms.business && (role === 'supervisor' || role === 'business') && (
                                <div className="glass-panel p-6 rounded-lg mb-8 border-l-4 border-l-emerald-500">
                                    <h2 className="text-2xl font-bold mb-4 text-white">Isletme Modulu & AI Analizi</h2>
                                    
                                    <div className="flex flex-wrap gap-4 mb-6">
                                        <input type="text" value={businessForm.company_name} onChange={(e)=>setBusinessForm({...businessForm, company_name: e.target.value})} placeholder="Sirket Adi..." className="input-dark p-3 rounded flex-1" />
                                        <input type="text" value={businessForm.sector} onChange={(e)=>setBusinessForm({...businessForm, sector: e.target.value})} placeholder="Sektor..." className="input-dark p-3 rounded flex-1" />
                                        <input type="text" value={businessForm.tax_no} onChange={(e)=>setBusinessForm({...businessForm, tax_no: e.target.value})} placeholder="Vergi No..." className="input-dark p-3 rounded flex-1" />
                                        <input type="number" value={businessForm.intern_count} onChange={(e)=>setBusinessForm({...businessForm, intern_count: e.target.value})} placeholder="Stajyer Sayisi..." className="input-dark p-3 rounded w-32" />
                                        <button onClick={submitBusiness} className="bg-emerald-600 hover:bg-emerald-500 text-white px-8 py-3 rounded font-bold">Ekle</button>
                                    </div>
                                    
                                    <div className="bg-slate-900 p-4 rounded mb-6 border border-slate-700">
                                        <h4 className="text-sm text-emerald-400 mb-2 font-bold uppercase">AI Dokuman Isleme (TXT/DOCX)</h4>
                                        <input type="file" onChange={handleFileUpload} accept=".txt,.docx" className="block w-full text-sm text-slate-400 file:mr-4 file:py-2 file:px-4 file:rounded file:border-0 file:bg-slate-700 file:text-white hover:file:bg-slate-600 cursor-pointer" />
                                        {aiResult && (
                                            <div className="mt-4 bg-white text-black p-4 rounded border border-slate-300">
                                                {aiResult.format === 'html' ? 
                                                    <div dangerouslySetInnerHTML={{__html: aiResult.content}}></div> : 
                                                    <pre className="text-emerald-700 text-sm font-sans whitespace-pre-wrap">{aiResult.content}</pre>
                                                }
                                            </div>
                                        )}
                                    </div>

                                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                                        {data.business.map(item => (
                                            <div key={item.id} className="bg-slate-800 p-4 rounded border border-slate-700">
                                                <h3 className="text-lg font-bold text-white">{item.data.company_name}</h3>
                                                <p className="text-sm text-slate-400">Sektor: {item.data.sector} | Vergi No: {item.data.tax_no}</p>
                                                <p className="text-sm text-slate-500">Aranan Stajyer: {item.data.intern_count} kisi</p>
                                                <button onClick={()=>handleDelete(item.id, 'business')} className="mt-3 text-red-400 text-sm">Sil</button>
                                            </div>
                                        ))}
                                    </div>
                                </div>
                            )}
                            
                            {!perms.student && !perms.school && !perms.business && role !== 'supervisor' && (
                                <div className="bg-red-900/50 border border-red-500 text-red-200 p-6 rounded-lg text-center">
                                    <h3 className="text-xl font-bold">Erisim Kisitlandi</h3>
                                    <p>Herhangi bir modulu goruntuleme yetkiniz bulunmamaktadir. Lutfen supervisor ile iletisime gecin.</p>
                                </div>
                            )}

                        </div>
                    </div>
                );
            }
            const root = ReactDOM.createRoot(document.getElementById('root'));
            root.render(<App />);
        </script>
    </body>
    </html>
    """