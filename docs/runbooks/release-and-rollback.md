# ปล่อยรุ่นใหม่และย้อนกลับ

รันด้วย Docker Compose บนเครื่องของเจ้าของ ภาพรวมอยู่ใน [16-deployment](../diagrams/16-deployment.md)

## ปล่อย

1. CI ของ commit ใน `main` ต้องผ่าน
2. เก็บ image ที่ใช้อยู่ไว้ย้อนกลับ: `docker tag solo-empire-event-hub:local solo-empire-event-hub:previous`
3. `git pull --ff-only`
4. `docker compose -f infra/event-hub/compose.yml up -d --build`

## ย้อนกลับ

1. `docker tag solo-empire-event-hub:previous solo-empire-event-hub:local`
2. `docker compose -f infra/event-hub/compose.yml up -d --no-build --force-recreate hub`

ห้ามใช้ `down -v` ข้อมูลของ MQTT อยู่ใน volume `mqtt-data` และข้อมูลของ hub อยู่ใน `infra/event-hub/.runtime` ทั้งสองอย่างไม่ย้อนตาม image

## ก่อนถือว่าเสร็จ

`docker compose -f infra/event-hub/compose.yml ps` บอกว่า healthy และ `curl http://127.0.0.1:8112/ready` ตอบ 200
