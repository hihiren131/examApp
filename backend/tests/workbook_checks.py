from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from app.main import app
from app.exam_workbooks import MEDIA_TYPE, MAX_BYTES, workbook_bytes

def check(response, code):
    assert response.status_code == code, (response.request.method, response.request.url, response.status_code, response.text[:1000])
    return response.json() if response.headers.get("content-type", "").startswith("application/json") else response.content

def login(client, role):
    check(client.post("/auth/login", json={"identifier": role+"@example.com", "password": "local-"+("admin" if role=="owner" else "user")+"-password"}), 200)

def change(data, callback):
    wb = load_workbook(BytesIO(data))
    callback(wb)
    out = BytesIO()
    wb.save(out)
    wb.close()
    return out.getvalue()

def header(wb, sheet, name):
    return next(c.column for c in wb[sheet][1] if c.value==name)

TEMPLATE="/staff/exam-workbook/template"
PREVIEW="/staff/exam-workbook/preview"
headers={"Content-Type":MEDIA_TYPE}
with TestClient(app) as admin, TestClient(app) as teacher, TestClient(app) as student, TestClient(app) as guest:
    login(admin,"owner")
    for role,client in (("teacher",teacher),("student",student)):
        check(admin.post("/admin/users",json={"role":role,"email":role+"@example.com","password":"local-user-password"}),201)
        login(client,role)
    for c,code in [(admin,200),(teacher,200),(student,403),(guest,401)]:
        check(c.get(TEMPLATE),code)
        # Authorization and origin checked even on invalid body.
        if code!=200:
            check(c.post(PREVIEW,content=b"not a workbook",headers=headers),code)
    f=teacher.get(TEMPLATE)
    assert f.headers["content-disposition"]=='attachment; filename="Exam_Template.xlsx"'
    assert f.headers["cache-control"]=="no-store"
    sample=check(f,200)
    assert sample[:2]==b"PK"
    check(teacher.post(PREVIEW,content=sample,headers={**headers,"Origin":"https://evil.example"}),403)
    check(teacher.post(PREVIEW,content=sample,headers={"Content-Type":"text/plain"}),415)
    check(teacher.post(PREVIEW,content=b"0"*(MAX_BYTES+1),headers=headers),413)
    check(teacher.post(PREVIEW,content=b"",headers=headers),422)
    check(teacher.post(PREVIEW,content=b"garbage",headers=headers),422)
    check(teacher.post(PREVIEW+"?default_positive=0",content=sample,headers=headers),422)
    check(teacher.post(PREVIEW+"?default_negative=0.123",content=sample,headers=headers),422)
    before=len(check(teacher.get("/staff/exams"),200))
    audit_before=len(check(admin.get("/admin/audit"),200)["entries"])
    def preview(data=sample, code=200, query=""):
        return check(teacher.post(PREVIEW+query,content=data,headers=headers),code)
    result=preview()
    assert result["question_count"]==2 and result["single_count"]==1 and result["multiple_count"]==1 and result["translated_count"]==2
    assert len(result["sections"])==1
    single,multi=result["sections"][0]["questions"]
    assert single["options"][1]["is_correct"]
    assert [o["is_correct"] for o in multi["options"]]==[True,False,True,False]
    assert multi["prompt_gu"]=="અવિભાજ્ય સંખ્યાઓ પસંદ કરો."

    # Out-of-order Gujarati rows still join by ID; remove explicit type, use defaults.
    def reorder(w):
        ws=w["Gujarati"]
        a,b=list(ws.values)[1:]
        ws.delete_rows(2,2);ws.append(b);ws.append(a)
        w["English"].cell(2,header(w,"English","Question Type")).value=None
        w["English"].cell(3,header(w,"English","Question Type")).value=None
        w["English"].cell(2,header(w,"English","Positive Marks")).value=None
        w["English"].cell(2,header(w,"English","Negative Marks")).value=None
    parsed=preview(change(sample,reorder),query="?default_positive=3.5&default_negative=0.75")
    a,b=parsed["sections"][0]["questions"]
    assert a["prompt_gu"]==single["prompt_gu"] and b["prompt_gu"]==multi["prompt_gu"]
    assert Decimal(a["positive_marks"])==Decimal("3.5") and Decimal(a["negative_marks"])==Decimal("0.75")
    assert a["kind"]=="single" and b["kind"]=="multiple"

    # A second subject is created by staff, not inferred/created from workbook text.
    s=check(teacher.post("/staff/subjects",json={"name":"Synthetic workbook reasoning"}),201)
    split=preview(change(sample,lambda w:setattr(w["English"]["B3"],"value",s["name"])))
    assert len(split["sections"])==2 and split["sections"][1]["subject_id"]==s["id"]

    def bad(fn, message):
        errors=preview(change(sample,fn),422)["detail"]
        assert isinstance(errors,list) and any(message.lower() in e["msg"].lower() for e in errors),errors
        assert all("sheet" in e and "row" in e and "column" in e for e in errors)
    bad(lambda w:setattr(w["English"]["A3"],"value",1),"Duplicate question ID")
    bad(lambda w:setattr(w["Gujarati"]["A3"],"value",99),"no matching English row")
    bad(lambda w:w["Gujarati"].delete_rows(3),"missing from Gujarati")
    bad(lambda w:setattr(w["English"]["B2"],"value","Does not exist"),"existing subject")
    bad(lambda w:setattr(w["English"]["D2"],"value",None),"Required value")
    bad(lambda w:setattr(w["English"]["E2"],"value",w["English"]["D2"].value),"distinct")
    bad(lambda w:setattr(w["English"]["H2"],"value","A,C"),"exactly one")
    for key in ("A,A","E","1","A,",""):
        bad(lambda w,k=key:setattr(w["English"]["H2"],"value",k),"Correct Answers")
    bad(lambda w:setattr(w["English"]["J2"],"value",-1),"Positive Marks")
    bad(lambda w:setattr(w["English"]["K2"],"value",0.123),"Negative Marks")
    bad(lambda w:setattr(w["English"]["C2"],"value","=1+2"),"formula")
    bad(lambda w:setattr(w["Gujarati"]["C2"],"value",None),"Required value")
    bad(lambda w:setattr(w["English"]["H1"],"value","Answers"),"Required column")
    bad(lambda w:setattr(w["English"]["A502"],"value",501),"Too many rows")
    preview(change(sample,lambda w:w.create_sheet("Other")),422)
    raw=BytesIO()
    with ZipFile(raw,"w",ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",b"x"*(33*1024*1024))
    preview(raw.getvalue(),422)
    # Empty Gujarati sheet is English-only; an ID-only row leaves that specific
    # question untranslated. Partial translations must never be imported.
    empty=preview(change(sample,lambda w:w["Gujarati"].delete_rows(2,2)))
    assert empty["translated_count"]==0
    def untranslated(w):
        for c in w["Gujarati"][3][1:]:
            c.value=None
    assert preview(change(sample,untranslated))["translated_count"]==1
    # 5-option export works, and text beginning with '=' stays literal, not a formula.
    sample_wide=workbook_bytes([("Maths",{"prompt":"= literal question","prompt_gu":"ગુજરાતી",
        "kind":"multiple","positive_marks":"1","negative_marks":"0","options":[
        {"label":str(i),"label_gu":str(i),"is_correct":i in (1,5)} for i in range(1,6)]})],5)
    wide=preview(sample_wide)["sections"][0]["questions"][0]
    assert wide["prompt"]=="= literal question" and len(wide["options"])==5 and wide["options"][4]["is_correct"]
    # Previews and failed workbooks never save exams or audit a successful mutation.
    assert len(check(teacher.get("/staff/exams"),200))==before
    # Only synthetic subject creation adds audit since earlier count.
    assert len(check(admin.get("/admin/audit"),200)["entries"])==audit_before+1
    category=check(teacher.post("/staff/exam-categories",json={"name":"Workbook test category"}),201)
    payload={"title":"Workbook QA exam","duration_minutes":5,"category_id":category["id"],"sections":result["sections"],"excel_imported":True}
    draft=check(teacher.post("/staff/exams",json=payload),201)
    eid=draft["id"]
    audit=check(admin.get("/admin/audit"),200)["entries"]
    latest=next(e for e in audit if e["entity_type"]=="exam" and e["entity_id"]==str(eid))
    assert "Excel import used" in latest["description"] and "2 questions" in latest["description"]
    assert "prime" not in latest["description"] and latest["actor_role"]=="teacher"
    export=f"/staff/exams/{eid}/workbook"
    check(guest.get(export),401);check(student.get(export),403)
    exported=check(admin.get(export),200)
    restored=preview(exported)
    assert restored["sections"]==result["sections"],restored
    check(teacher.put(f"/staff/exams/{eid}",json={**payload,"revision":draft["revision"]+1}),409)
    published=check(teacher.post(f"/staff/exams/{eid}/publish",json={"revision":draft["revision"]}),200)
    check(teacher.put(f"/staff/exams/{eid}",json={**payload,"revision":published["revision"]}),409)
    attempt=check(student.post(f"/student/exams/{eid}/start",json={"agreed":True,"language":"gu"}),200)
    qs=attempt["sections"][0]["questions"]
    assert qs[0]["prompt"]==single["prompt_gu"] and qs[1]["prompt"]==multi["prompt_gu"]
    assert "correct_option_ids" not in qs[1] and all("is_correct" not in o for o in qs[1]["options"])
    aid=attempt["id"]
    for q,indices in zip(qs,[(1,),(0,2)]):
        check(student.post(f"/student/attempts/{aid}/response",json={"question_id":q["id"],"selected_option_ids":[q["options"][i]["id"] for i in indices]}),200)
    final=check(student.post(f"/student/attempts/{aid}/submit"),200)
    assert final["score"]==3,final
    check(teacher.post(f"/staff/exams/{eid}/return-to-draft",json={"revision":published["revision"]}),409)
print("Workbook import, validation, security, export, audit and scoring checks passed.")
