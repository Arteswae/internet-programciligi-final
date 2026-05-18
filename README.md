# Gelişmiş Mikroservis Mimari Admin Paneli

Bu proje; Supervisor tarafından dinamik olarak yönetilebilen öğrenci, okul ve işletme panellerini barındıran, RabbitMQ RPC tabanlı loglama sistemi ve yapay zeka dosya analiz (MCP/RAG) motoruna sahip gelişmiş bir web otomasyon sistemidir.

## 🐳 Docker Konteyner Linkleri ve Uygulama Adresleri
- **Görsel Admin Paneli (React / Tailwind & FastAPI):** http://localhost:8000
- **RabbitMQ Yönetim Paneli:** http://localhost:15672
- **PostgreSQL Veritabanı Portu:** 5432
- **Redis Önbellek Portu:** 6379

## 🔑 Kimlik Doğrulama ve Bağlantı Bilgileri
- **PostgreSQL Kullanıcı Adı:** admin
- **PostgreSQL Şifre:** 123
- **PostgreSQL Veritabanı:** admin_db
- **RabbitMQ Kullanıcı Adı:** rmq_user
- **RabbitMQ Şifre:** rmq_password

## 👤 Örnek Kullanıcı Tanımlamaları
- **Rol:** Supervisor
- **Kullanıcı Adı:** admin
- **Şifre:** 123
*(Sistemde yer alan öğrenci, okul ve işletme grupları ve bu grupların CRUD yetki matrisleri PostgreSQL üzerinde JSONB veri tipinde dinamik olarak yönetilmektedir.)*

github linki: https://github.com/Arteswae/internet-programciligi-final

## 🤖 Yapay Zeka Dosya Analiz Senaryoları
Sistem üzerindeki yapay zeka paneline yüklenen `.txt` uzantılı dosyalardaki yapay zeka komutları otomatik işlenmekte; `.docx` formatındaki Word belgeleri ise analiz edilerek otomatik olarak düzenlenebilir HTML şablonlarına dönüştürülmektedir.