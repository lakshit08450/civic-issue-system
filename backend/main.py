from fastapi import FastAPI, Depends, Form, HTTPException, UploadFile, File
from sqlalchemy.orm import Session
from sqlalchemy import func
from database import SessionLocal
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import models
import shutil
import os

app = FastAPI()

app.add_middleware(
  CORSMiddleware,
  allow_origins=["http://localhost:5173","http://127.0.0.1:5173"],
  allow_credentials=True,
  allow_methods=["*"],
  allow_headers=["*"],
)

UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")

# Dependency to get DB session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Citizen: Create complaint
@app.post("/complaints/")
def create_complaint(
    category: str = Form(...),
    description: str = Form(...),
    name: str = Form(...),
    location: str = Form(...),
    photo: UploadFile = File(None),
    db: Session = Depends(get_db)
):
    photo_path = None
    if photo:
        photo_path = os.path.join(UPLOAD_DIR, photo.filename)
        with open(photo_path, "wb") as buffer:
            shutil.copyfileobj(photo.file, buffer)

    # Case-insensitive search for a free employee in this department
    employee = (
        db.query(models.Employee)
        .filter(
            func.lower(models.Employee.department) == category.lower(),
            models.Employee.status == models.EmployeeStatus.free
        )
        .first()
    )

    if not employee:
        complaint = models.Complaint(
            category=category,
            description=description,
            name=name,
            location=location,
            status=models.ComplaintStatus.pending,
            photo_path=photo_path
        )
        db.add(complaint)
        db.commit()
        db.refresh(complaint)

        return {
            "id": complaint.id,
            "status": complaint.status,
            "assigned_to": "No employee available yet",
            "photo": complaint.photo_path
        }

    # Assign complaint to employee
    complaint = models.Complaint(
        category=category,
        description=description,
        name=name,
        location=location,
        status=models.ComplaintStatus.assigned,
        employee_id=employee.id,
        photo_path=photo_path
    )
    db.add(complaint)

    # Mark employee busy
    employee.status = models.EmployeeStatus.busy

    db.commit()
    db.refresh(complaint)

    return {
        "id": complaint.id,
        "status": complaint.status,
        "assigned_to": employee.name,
        "photo": complaint.photo_path
    }


# Citizen: Track complaint
@app.get("/complaints/{complaint_id}")
def track_complaint(complaint_id: int, db: Session = Depends(get_db)):
    complaint = db.query(models.Complaint).filter_by(id=complaint_id).first()

    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")

    assigned_to = "No employee assigned yet"
    if complaint.employee:
        assigned_to = complaint.employee.name

    return {
        "id": complaint.id,
        "category": complaint.category,
        "description": complaint.description,
        "name": complaint.name,
        "location": complaint.location,
        "status": complaint.status,
        "assigned_to": assigned_to,
        "photo": complaint.photo_path
    }
# ==========================
# Admin: Get all complaints
# ==========================
@app.get("/admin/complaints")
def get_all_complaints(department: str = None, db: Session = Depends(get_db)):
    query = db.query(models.Complaint)
    if department:
        query = query.join(models.Employee).filter(
            func.lower(models.Employee.department) == department.lower()
        )
    complaints = query.all()

    return [
        {
            "id": c.id,
            "category": c.category,
            "description": c.description,
            "name": c.name,
            "location": c.location,
            "status": c.status,
            "assigned_to": c.employee.name if c.employee else None,
            "photo": c.photo_path
        }
        for c in complaints
    ]



# ==========================
# Admin: Get employees list
# ==========================
@app.get("/admin/employees")
def get_all_employees(db: Session = Depends(get_db)):
    employees = db.query(models.Employee).all()
    return [
        {
            "id": e.id,
            "name": e.name,
            "department": e.department,
            "status": e.status
        }
        for e in employees
    ]
# ==========================
# Employee Login (by ID)
# ==========================
@app.post("/employee/login")
def employee_login(employee_id: int = Form(...), db: Session = Depends(get_db)):
    employee = db.query(models.Employee).filter_by(id=employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    return {"id": employee.id, "name": employee.name, "department": employee.department}

@app.get("/employee/{employee_id}/complaints")
def get_employee_complaints(employee_id: int, db: Session = Depends(get_db)):
    employee = db.query(models.Employee).filter_by(id=employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    return [
        {
            "id": c.id,
            "category": c.category,
            "description": c.description,
            "status": c.status,
            "location": c.location,
        }
        for c in employee.complaints
    ]

@app.post("/employee/complaints/{complaint_id}/resolve")
def resolve_complaint(
    complaint_id: int,
    employee_id: int = Form(...),  # sent from frontend
    db: Session = Depends(get_db)
):
    complaint = db.query(models.Complaint).filter_by(id=complaint_id).first()

    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")

    # Ensure only assigned employee can resolve it
    if complaint.employee_id != employee_id:
        raise HTTPException(status_code=403, detail="Not authorized to resolve this complaint")

    # Update complaint status
    complaint.status = models.ComplaintStatus.resolved

    # Free the employee again
    employee = db.query(models.Employee).filter_by(id=employee_id).first()
    if employee:
        employee.status = models.EmployeeStatus.free

    db.commit()
    db.refresh(complaint)

    return {
        "id": complaint.id,
        "status": complaint.status,
        "message": "Complaint marked as resolved ✅"
    }



# Root route (so hitting `/` doesn’t 404)
@app.get("/")
def root():
    return {"message": "Civic Issue Reporting API is running 🚀"}






