import pika
import json
import time
import sys
import psycopg2
from psycopg2.extras import RealDictCursor
import redis

def get_db_connection():
    return psycopg2.connect(
        host="postgres",
        database="admin_db",
        user="admin",
        password="123",
        cursor_factory=RealDictCursor
    )

def get_redis_connection():
    return redis.Redis(host='redis', port=6379, decode_responses=True)

def start_rpc_consumer():
    print("[CONSUMER] Connecting to RabbitMQ...", flush=True)
    connection = None
    for i in range(15):
        try:
            connection = pika.BlockingConnection(pika.ConnectionParameters(host='rabbitmq'))
            break
        except Exception:
            time.sleep(2)
            
    if not connection:
        print("[CONSUMER] ERROR: Failed to connect to RabbitMQ!", flush=True)
        sys.exit(1)

    redis_client = get_redis_connection()

    channel = connection.channel()
    channel.queue_declare(queue='rpc_queue')
    print("[CONSUMER] Connected! Waiting for requests...", flush=True)

    def on_request(ch, method, props, body):
        request_data = json.loads(body)
        action = request_data.get('action')
        payload = request_data.get('payload', {})
        print(f"[CONSUMER] Received Action: {action}", flush=True)
        
        response = {"status": "ERROR", "message": "Bilinmeyen islem"}

        try:
            if action.startswith("CREATE_"):
                record_type = action.split("_")[1].lower()
                
                # Validation check: Ensure data exists and is a dict
                data = payload.get('data')
                if not isinstance(data, dict):
                    raise ValueError("Gecersiz veri formati. JSON sozluk bekleniyor.")

                conn = get_db_connection()
                cur = conn.cursor()
                cur.execute(
                    "INSERT INTO dynamic_records (record_type, data) VALUES (%s, %s) RETURNING id;", 
                    (record_type, json.dumps(data))
                )
                new_id = cur.fetchone()["id"]
                conn.commit()
                cur.close()
                conn.close()

                # Redis Cache
                cache_key = f"record:{record_type}:{new_id}"
                redis_client.setex(cache_key, 3600, json.dumps(data))

                response = {"status": "SUCCESS", "id": new_id, "message": f"{record_type} basariyla olusturuldu."}

            elif action == "DELETE_RECORD":
                record_id = payload.get('id')
                
                conn = get_db_connection()
                cur = conn.cursor()
                
                # Fetch record type before deleting for cache invalidation
                cur.execute("SELECT record_type FROM dynamic_records WHERE id = %s;", (record_id,))
                row = cur.fetchone()
                if row:
                    record_type = row['record_type']
                    cur.execute("DELETE FROM dynamic_records WHERE id = %s;", (record_id,))
                    conn.commit()
                    
                    # Redis Cache Invalidation
                    cache_key = f"record:{record_type}:{record_id}"
                    redis_client.delete(cache_key)

                    response = {"status": "SUCCESS", "message": f"Kayit {record_id} silindi."}
                else:
                    response = {"status": "ERROR", "message": "Kayit bulunamadi."}

                cur.close()
                conn.close()
                
            elif action == "AI_TXT_PROMPT":
                # Backend will simulate the generation and insert it directly here for the async flow.
                # In this specific flow, since it's just generating fake records, we'll do it right now.
                import random
                names = ["Ali Yilmaz", "Ayse Demir", "Mehmet Celik", "Fatma Kaya", "Caner Bulut"]
                departments = ["Bilgisayar Muh.", "Yazilim Muh.", "Elektrik Muh."]
                
                conn = get_db_connection()
                cur = conn.cursor()
                created_ids = []
                for _ in range(3):
                    trainee_data = {
                        "course": random.choice(departments),
                        "internship_place": "Yapay Zeka Tarafindan Uretildi",
                        "late_application": random.choice([True, False]),
                        "trainee_name": random.choice(names)
                    }
                    cur.execute(
                        "INSERT INTO dynamic_records (record_type, data) VALUES (%s, %s) RETURNING id;", 
                        ("student", json.dumps(trainee_data))
                    )
                    created_ids.append(cur.fetchone()["id"])
                    
                    # Redis Cache
                    cache_key = f"record:student:{created_ids[-1]}"
                    redis_client.setex(cache_key, 3600, json.dumps(trainee_data))

                conn.commit()
                cur.close()
                conn.close()
                
                response = {"status": "SUCCESS", "message": f"3 sahte kayit uretildi.", "ids": created_ids}

        except Exception as e:
            response = {"status": "ERROR", "message": str(e)}

        ch.basic_publish(
            exchange='',
            routing_key=props.reply_to,
            properties=pika.BasicProperties(correlation_id=props.correlation_id),
            body=json.dumps(response)
        )
        ch.basic_ack(delivery_tag=method.delivery_tag)

    channel.basic_qos(prefetch_count=1)
    channel.basic_consume(queue='rpc_queue', on_message_callback=on_request)
    channel.start_consuming()

if __name__ == "__main__":
    start_rpc_consumer()