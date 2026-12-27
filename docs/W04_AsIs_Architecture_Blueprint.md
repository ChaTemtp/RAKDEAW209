# W04 As-Is Architecture Blueprint — ColdStore-v1 (coldstore_legacy.py)

**รายวิชา:** ENGSE209 วิวัฒนาการและการบำรุงรักษาซอฟต์แวร์  
**ใบงาน:** LAB-ENGSE209-W04 Reverse Engineering & As-Is Architecture Blueprint Recovery  
**ทีม:** คนรักเดียว  
**สาขา:** `docs/w04-asis-blueprint` → `develop`  
**เป้าหมายรอบนี้:** Gate 1 Review

| รหัสนักศึกษา | ชื่อ-สกุล |
|---|---|
| 67543210045-0 | นายวีราวัชร์ สุประดิษฐ์พงศ์ |
| 67543210017-9 | นายไตรภพ ก๋องใจ |
| 67543210020-3 | นัฐพงศ์ รอดอินทร์ |
| 67543210016-1 | ชยานันท์ เพชรรักษ์ |

---

## 1. ภาพรวมและวิธีการ

เอกสารนี้กู้คืนสถาปัตยกรรมปัจจุบัน (As-Is) ของ `coldstore_legacy.py` จากซอร์สโค้ดจริง โดยไม่แก้ไขโค้ดเดิม มี 2 ขั้น:

1. **Static Analysis:** สคริปต์ `docs/analyze_legacy.py` ใช้โมดูล `ast` ของ Python อ่านโครงสร้างโค้ด แล้วนับจำนวนบรรทัด ตัวแปร global ที่ใช้ จุดตัดสินใจ และการเรียกฟังก์ชัน ผลลัพธ์อยู่ใน `docs/static_analysis_summary.txt`
2. **Diagrams-as-Code:** เขียนแผนภาพ 4 แบบด้วย Mermaid.js โดยอ้างอิงเลขบรรทัดจริงทุกแผนภาพ

ค่าความซับซ้อนที่สคริปต์คำนวณได้ ตรวจเทียบกับเครื่องมือ `radon cc` แล้วตรงกันทุกฟังก์ชัน

### คำสั่งที่ใช้

```bash
python docs/analyze_legacy.py --out docs/static_analysis_summary.txt
```

---

## 2. สรุปผล Static Analysis

ไฟล์มี 331 บรรทัด, 8 ฟังก์ชัน และตัวแปรระดับโมดูล 6 ตัว

| ฟังก์ชัน | บรรทัด | LOC | ตัวแปร global (R/W) | if | elif | for | while | except | CC |
|---|---|---|---|---|---|---|---|---|---|
| `init_system_data` | 24–84 | 61 | global_inventory [W] | 0 | 0 | 0 | 0 | 0 | 1 |
| `load_data_from_disk` | 87–104 | 18 | global_inventory [W], DATA_FILE_PATH [R] | 1 | 0 | 0 | 0 | 1 | 3 |
| `save_data_to_disk` | 106–114 | 9 | global_inventory [R], DATA_FILE_PATH [R] | 0 | 0 | 0 | 0 | 1 | 2 |
| `process_inbound` | 117–178 | **62** | global_inventory [RW] | 3 | 1 | 0 | 0 | 2 | 7 |
| `process_outbound_order` | 180–214 | 35 | global_inventory [RW] *ผ่าน alias `item`* | 3 | 0 | 0 | 0 | 1 | 5 |
| `simulate_sensor_telemetry` | 217–271 | 55 | global_inventory [RW] *ผ่าน alias `prod`*, global_sensors [RW] | 3 | 2 | 2 | 0 | 0 | **8** |
| `view_inventory_status` | 274–291 | 18 | global_inventory [R] | 1 | 0 | 1 | 0 | 0 | 3 |
| `main_menu` | 294–328 | 35 | global_current_user [R], DATA_FILE_PATH [R] | 1 | 5 | 0 | 1 | 0 | **8** |

*CC = Cyclomatic Complexity โดยประมาณ = จำนวนจุดตัดสินใจ + 1*

**ข้อค้นพบจากตาราง**

- `global_inventory` ถูกใช้ใน 7 จาก 8 ฟังก์ชัน และถูกแก้ค่าใน 5 ฟังก์ชัน ข้อมูลกลางก้อนเดียวจึงผูกทุกส่วนของโปรแกรมไว้ด้วยกัน
- มี **การแก้ข้อมูลแบบแอบแฝง (hidden write)** 2 จุด คือ `item["quantity"] -= req_qty` (L206) และ `prod["degradation_penalty_hours"] += 24` (L263) ทั้งสองจุดไม่ได้เขียนชื่อ `global_inventory` ตรงๆ แต่แก้ข้อมูลกลางผ่านตัวแปรที่ชี้ไปที่ข้อมูลก้อนเดียวกัน
- `save_data_to_disk()` ถูกเรียก **7 ครั้งจาก 5 ฟังก์ชัน** ทุกเส้นทางที่บันทึกข้อมูลต้องผ่านฟังก์ชันเดียวที่ไม่ปลอดภัย (ดู Hotspot H2)
- `simulate_sensor_telemetry` และ `main_menu` มี CC = 8 ซึ่งชนเพดาน 8 ที่ทีมตั้งไว้ใน W02 พอดี
- ตัวแปร `global_system_logs` และ `global_is_locked` **ไม่ถูกใช้เลย** (dead code) และ `init_system_data` ประกาศ `global global_sensors` ทั้งที่ไม่ได้ใช้

---

## 3. แผนภาพ As-Is Architecture

### 3.1 As-Is Call Graph (Flowchart)

แสดงการเรียกฟังก์ชันทั้งหมดเริ่มจาก `main_menu()` กล่องสีแดงคือ `save_data_to_disk()` ซึ่งถูกเรียกจาก 7 จุด

```mermaid
flowchart LR
    START(["__main__<br/>L330"]) --> MM["main_menu()<br/>L294–328 · CC 8"]
    MM --> LD["load_data_from_disk()<br/>L87–104"]
    LD -->|"ไม่มีไฟล์"| INIT1["init_system_data()"] --> S1[["save_data_to_disk()<br/>#1 L104"]]
    LD -->|"JSON เสีย (except)"| INIT2["init_system_data()<br/>fallback L101"]
    MM --> LOOP{"while True<br/>เลือกเมนู"}
    LOOP -->|"1"| VIEW["view_inventory_status()<br/>L274–291"]
    LOOP -->|"2"| IN["process_inbound()<br/>L117–178 · CC 7"]
    IN -->|"SKU ซ้ำ"| S2[["save_data_to_disk()<br/>#2 L134"]]
    IN -->|"SKU ใหม่"| S3[["save_data_to_disk()<br/>#3 L172"]]
    LOOP -->|"3"| OUT["process_outbound_order()<br/>L180–214 · CC 5"]
    OUT -->|"สต็อกพอ"| S4[["save_data_to_disk()<br/>#4 L208"]]
    LOOP -->|"4"| SEN["simulate_sensor_telemetry()<br/>L217–271 · CC 8"]
    SEN -->|"หลังลูป 5 รอบ"| S5[["save_data_to_disk()<br/>#5 L270"]]
    LOOP -->|"5"| S6[["save_data_to_disk()<br/>#6 L321"]]
    LOOP -->|"6"| S7[["save_data_to_disk()<br/>#7 L325"]] --> EXIT(["sys.exit(0)"])

    classDef save fill:#ffd6d6,stroke:#c0392b,stroke-width:2px,color:#000
    classDef hot fill:#fff3cd,stroke:#d68910,color:#000
    class S1,S2,S3,S4,S5,S6,S7 save
    class SEN,MM,IN hot
```

*หลังแต่ละเมนู (1–5) ทำงานเสร็จ โปรแกรมวนกลับไปที่ `while True` ทุกครั้ง แผนภาพไม่ได้วาดเส้นวนกลับเพื่อไม่ให้เส้นทับกัน*

### 3.2 As-Is Module Diagram (Class Diagram)

ทั้งระบบอยู่ในโมดูลเดียว ไม่มีคลาส ข้อมูลจริงทั้งหมดเป็น dict

```mermaid
classDiagram

    class coldstore_legacy {
        <<module · 331 lines>>
        +dict global_inventory
        +list global_sensors
        +list global_system_logs  ⟵ unused
        +str global_current_user = "admin"
        +bool global_is_locked = False  ⟵ unused
        +str DATA_FILE_PATH = "coldstore_data.json"
        +init_system_data() None
        +load_data_from_disk() None
        +save_data_to_disk() None
        +process_inbound() None
        +process_outbound_order() None
        +simulate_sensor_telemetry() None
        +view_inventory_status() None
        +main_menu() None
    }

    class InventoryItem {
        <<dict value in global_inventory>>
        name : str
        quantity : int
        current_expiry_date : str
        degradation_penalty_hours : int
        ...12 keys
    }

    class SensorReading {
        <<dict item in global_sensors>>
        reading_id : str
        zone_id : str
        temperature : float
        ...5 keys
    }

    class StdLib {
        <<external dependencies>>
        json : load / dump
        os : path.exists
        time : sleep(0.5), sleep(0.3)
        random : จำลองเซนเซอร์
        datetime : timestamp
        sys : exit
    }

    coldstore_legacy "1" *-- "0..*" InventoryItem : global_inventory[sku]
    coldstore_legacy "1" *-- "0..*" SensorReading : global_sensors[]
    coldstore_legacy ..> StdLib : import
```

**หมายเหตุ:** `save_data_to_disk()` เขียนลงไฟล์แค่ `global_inventory` ส่วน `global_sensors` อยู่ในหน่วยความจำอย่างเดียว ปิดโปรแกรมเมื่อไหร่ ประวัติเซนเซอร์ก็หายหมด

### 3.3 As-Is Data Model (ER Diagram)

สกัดจาก dict literal ที่ L28–83, L157–170 (InventoryItem) และ L244–250 (SensorReading) ส่วน `STORAGE_ZONE` ไม่มีอยู่จริงในข้อมูล มันถูกเขียนตายตัวเป็น if/elif ใน `process_inbound` (L146–151) และใน `simulate_sensor_telemetry` (L224)

```mermaid
erDiagram
    STORAGE_ZONE ||--o{ INVENTORY_ITEM : "stores (zone_id)"
    STORAGE_ZONE ||--o{ SENSOR_READING : "reports (zone_id)"

    INVENTORY_ITEM {
        string sku PK "key ของ global_inventory เช่น VAC-COV-001"
        string name
        string category "VACCINE / MEDICINE / FOOD (ไม่มีการตรวจ)"
        int quantity "ติดลบได้ (ไม่มีการตรวจ)"
        string unit "vial / dose / box / kg"
        float price_per_unit "THB"
        string zone_id FK "ไม่มีการบังคับความถูกต้อง"
        float temp_min "องศา C"
        float temp_max "องศา C"
        string mfg_date "YYYY-MM-DD เก็บเป็น str"
        string base_expiry_date "YYYY-MM-DD เก็บเป็น str"
        string current_expiry_date "ไม่เคยถูกอัปเดต"
        int degradation_penalty_hours "+24 ต่อการละเมิด 1 ครั้ง"
    }

    SENSOR_READING {
        string reading_id PK "SENS-REC-#### สุ่ม อาจซ้ำ"
        string zone_id FK
        float temperature "round 2 ตำแหน่ง"
        float humidity "round 2 ตำแหน่ง"
        string timestamp "YYYY-MM-DD HH:MM:SS"
    }

    STORAGE_ZONE {
        string zone_id PK "FREEZER-Z1 / CHILL-Z2 / AMBIENT-Z3"
        float temp_min "hard-coded L146–151"
        float temp_max "hard-coded L146–151"
    }
```

**ข้อสังเกตด้านข้อมูล**

- วันที่ทั้งหมดเก็บเป็น `str` ไม่ใช่ `date` จึงไม่มีการตรวจรูปแบบ (Primitive Obsession)
- `degradation_penalty_hours` เพิ่มขึ้นได้เรื่อยๆ แต่ `current_expiry_date` ไม่เคยถูกคำนวณใหม่ ช่องว่างตรงนี้คือสิ่งที่ CR-01 ต้องปิด
- `reading_id` สุ่มจาก 1000–9999 อาจซ้ำกันได้ จึงใช้เป็น Primary Key จริงไม่ได้

### 3.4 As-Is Sequence Diagram — Race Condition ใน `process_outbound_order()`

กรณีมีสองคำสั่งเบิก SKU เดียวกันพร้อมกัน เช่น โปรแกรมถูกรันแบบหลายเธรดหรือเป็นบริการหลายผู้ใช้ในอนาคต สต็อกมีอยู่ 1,000 และแต่ละคำสั่งขอ 900 ทั้งสองคำสั่งผ่านการตรวจที่ L203 ก่อนที่จะมีใครหักสต็อก ผลคือสต็อกติดลบ −800 ซึ่งตรงกับผลทดสอบ W01 (ในแผนภาพ `outbound [A]`/`[B]` คือ `process_outbound_order()` สองครั้งที่ทำงานพร้อมกัน และ `inv` คือ `global_inventory`)

```mermaid
sequenceDiagram
    autonumber
    actor A as Operator A
    actor B as Operator B
    participant PA as outbound [A]
    participant PB as outbound [B]
    participant INV as global_inventory
    participant SAVE as save_data_to_disk
    participant F as JSON file

    A->>PA: เมนู 3 · ขอ 900
    B->>PB: เมนู 3 · ขอ 900
    PA->>INV: item = inv[sku] (L191)
    PB->>INV: item = inv[sku] (L191)

    rect rgb(255, 225, 225)
        Note over PA,INV: ⚠ RACE WINDOW (check-then-act, ไม่มี lock)
        PA->>INV: check 1000 ≥ 900 ✔ (L203)
        PB->>INV: check 1000 ≥ 900 ✔ (L203)
        Note over PA,PB: time.sleep(0.5) ทั้งคู่ (L205)
        PA->>INV: quantity -= 900 → 100 (L206)
        PB->>INV: quantity -= 900 → −800 ❌ (L206)
    end

    PA->>SAVE: save (L208)
    SAVE->>F: open("w") + dump
    PB->>SAVE: save (L208)
    SAVE->>F: open("w") + dump (ทับ)
    PA-->>A: SUCCESS · เหลือ 100
    PB-->>B: SUCCESS · เหลือ −800
```

---

## 4. Identified Architectural Hotspots

จัดอันดับตามผลกระทบต่อความถูกต้องของข้อมูลวัคซีน และความเสี่ยงเวลาแก้โค้ด

| # | ระดับ | Hotspot | ตำแหน่ง | เหตุผลทางเทคนิค |
|---|---|---|---|---|
| H1 | 🔴 **High** | Race Condition ตอนเบิกของ | `process_outbound_order` L203–206 | ตรวจสต็อก (L203) กับหักสต็อก (L206) แยกจากกัน มี `time.sleep(0.5)` คั่นกลาง และไม่มี lock หรือ transaction สองคำสั่งพร้อมกันจึงผ่านการตรวจทั้งคู่ สต็อกติดลบ −800 (ยืนยันแล้วใน W01) การหักสต็อกยังทำผ่าน alias `item` ทำให้ไล่หาจุดแก้ข้อมูลได้ยาก |
| H2 | 🔴 **High** | การบันทึกไฟล์ไม่เป็น atomic และกลืน error | `save_data_to_disk` L106–114 | `open(..., "w")` ล้างไฟล์เป็น 0 ไบต์ก่อนเขียน ถ้าไฟดับหรือโปรแกรมพังระหว่าง `json.dump` ข้อมูลหายทั้งหมด และ `except Exception` แค่พิมพ์ข้อความ ผู้เรียกไม่รู้ว่าบันทึกล้มเหลว ฟังก์ชันนี้ถูกเรียก 7 จุด ความเสี่ยงจึงกระจายไปทุกเมนู |
| H3 | 🔴 **High** | Fallback เงียบ จนข้อมูลจริงถูกเขียนทับ | `load_data_from_disk` L97–101 | ถ้า JSON เสีย โปรแกรมโหลดข้อมูลจำลอง 4 รายการแทนแบบเงียบๆ พอผู้ใช้ทำรายการใดๆ ที่เรียก `save_data_to_disk()` ข้อมูลจำลองจะเขียนทับไฟล์จริง ข้อมูลคลังที่เหลืออยู่หายถาวร |
| H4 | 🟠 **Medium** | Global mutable state ผูกทุกฟังก์ชันไว้ด้วยกัน | `global_inventory` (L16) | ถูกใช้ 7/8 ฟังก์ชัน ถูกแก้ 5 ฟังก์ชัน และมี hidden write ผ่าน alias 2 จุด (`item`, `prod`) แก้จุดหนึ่งกระทบทั้งระบบ เขียน unit test แยกฟังก์ชันไม่ได้ และเป็นต้นเหตุของ H1 |
| H5 | 🟠 **Medium** | ตรรกะเซนเซอร์ผูกติดกับข้อมูลคลัง และ penalty ไม่ลดวันหมดอายุ | `simulate_sensor_telemetry` L217–271 | ฟังก์ชันเดียวทำ 4 อย่าง คือสร้างข้อมูลเซนเซอร์ ตรวจอุณหภูมิ แก้สต็อก และบันทึกไฟล์ (CC = 8 ชนเพดาน) บวก penalty +24 ชม. แต่ไม่เคยแก้ `current_expiry_date` และ `global_sensors` ไม่ถูกบันทึกลงไฟล์ ส่วนนี้คือจุดที่ CR-01 ต้องแก้ |
| H6 | 🟠 **Medium** | ไม่ตรวจค่าที่รับเข้า และหน้าจอปนกับตรรกะ | `process_inbound` L117–178 | ฟังก์ชันยาวที่สุด (62 LOC, CC = 7) กรณี SKU ซ้ำ (L131–133) ไม่ตรวจค่าติดลบ ใส่ −5,000 แล้วสต็อกเป็น −3,900 (ยืนยันใน W01) และขอบเขตอุณหภูมิเขียนตายตัวด้วย if/elif (L146–151) |

**จุดเล็กที่ควรเก็บกวาดภายหลัง (Low):** ตัวแปร `global_system_logs` และ `global_is_locked` ไม่ถูกใช้, `DATA_FILE_PATH` เป็น relative path ตายตัว และ `main_menu` มี CC = 8 จาก if/elif 6 ทาง

### ลำดับที่เสนอให้แก้ (เชื่อมกับ W05 ขึ้นไป)

1. เขียน characterization test ด้วย PyTest จับพฤติกรรมเดิมไว้ก่อน
2. แก้ H2/H3 ด้วย atomic write (เขียนไฟล์ชั่วคราวแล้ว `os.replace`) และให้ error แจ้งผู้เรียกจริง
3. แก้ H1 ด้วยการตรวจและหักสต็อกในขั้นเดียว (lock หรือ compare-and-set)
4. แยก H4/H5 เป็นชั้น Repository / Service / UI แล้วค่อยเพิ่ม CR-01 บนโครงสร้างใหม่

---

## 5. ไฟล์ที่ส่งมอบใน Gate 1

| ไฟล์ | รายละเอียด |
|---|---|
| `docs/analyze_legacy.py` | สคริปต์ Static Analysis ด้วย `ast` |
| `docs/static_analysis_summary.txt` | ผลลัพธ์จากการรันสคริปต์ |
| `docs/W04_AsIs_Architecture_Blueprint.md` | เอกสารนี้ (Mermaid 4 แผนภาพ + Hotspots) |
| `docs/W04_AsIs_Architecture_Blueprint.pdf` | ฉบับ PDF สำหรับนำเสนอ Gate 1 |
