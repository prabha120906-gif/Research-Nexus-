import os
import mysql.connector
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))


app = Flask(__name__)
# Enable CORS for all routes dynamically
CORS(app)

UPLOAD_FOLDER = os.path.join(os.getcwd(), 'uploads')
ALLOWED_EXTENSIONS = {'pdf', 'docx', 'ppt', 'pptx'}
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_db_connection():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        auth_plugin='mysql_native_password'
    )


def init_db():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # 1. Project Document Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS Project_Document (
                Document_ID INT AUTO_INCREMENT PRIMARY KEY,
                Project_ID INT NOT NULL, 
                Uploaded_By_Student_ID INT NOT NULL,
                File_Name VARCHAR(255) NOT NULL, 
                File_Path VARCHAR(500) NOT NULL,
                Doc_Type VARCHAR(50) DEFAULT 'Report', 
                Student_Message TEXT,
                Faculty_Feedback TEXT, 
                Status VARCHAR(50) DEFAULT 'Pending',
                Uploaded_At TIMESTAMP DEFAULT CURRENT_TIMESTAMP, 
                Reviewed_At DATETIME,
                FOREIGN KEY (Uploaded_By_Student_ID) REFERENCES Student(Student_ID)
            )
        """)
        
        # 2. Dashboard Notification Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS Dashboard_Notification (
                Notification_ID INT AUTO_INCREMENT PRIMARY KEY,
                Recipient_User_ID INT NOT NULL,
                Recipient_Role VARCHAR(50) NOT NULL,
                Title VARCHAR(255) NOT NULL,
                Message TEXT NOT NULL,
                Is_Read BOOLEAN DEFAULT FALSE,
                Created_At TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 3. Project Tasks Table (For Team Member Workspace)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS Project_Task (
                Task_ID INT AUTO_INCREMENT PRIMARY KEY,
                Project_ID INT NOT NULL,
                Assigned_To_Student_ID INT NOT NULL,
                Assigned_By_User_ID INT NOT NULL,
                Assigned_By_Role VARCHAR(50) DEFAULT 'Leader',
                Task_Title VARCHAR(255) NOT NULL,
                Task_Description TEXT,
                Priority VARCHAR(20) DEFAULT 'Medium',
                Status VARCHAR(50) DEFAULT 'Pending',
                Due_Date DATE,
                Created_At TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                Updated_At DATETIME,
                FOREIGN KEY (Project_ID) REFERENCES Project_Team(Team_ID),
                FOREIGN KEY (Assigned_To_Student_ID) REFERENCES Student(Student_ID)
            )
        """)

        # 4. Faculty Project Table (Faculty-to-Faculty Collaboration)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS Faculty_Project (
                Faculty_Project_ID INT AUTO_INCREMENT PRIMARY KEY,
                Project_Title VARCHAR(255) NOT NULL,
                Domain VARCHAR(100),
                Description TEXT,
                Leader_Faculty_ID INT NOT NULL,
                Created_At TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (Leader_Faculty_ID) REFERENCES Faculty(Faculty_ID) ON DELETE CASCADE
            )
        """)

        # 5. Faculty Project Member Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS Faculty_Project_Member (
                ID INT AUTO_INCREMENT PRIMARY KEY,
                Faculty_Project_ID INT NOT NULL,
                Faculty_ID INT NOT NULL,
                Role VARCHAR(50) DEFAULT 'Member',
                Joined_At TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (Faculty_Project_ID) REFERENCES Faculty_Project(Faculty_Project_ID) ON DELETE CASCADE,
                FOREIGN KEY (Faculty_ID) REFERENCES Faculty(Faculty_ID) ON DELETE CASCADE
            )
        """)

        # 6. Faculty Task Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS Faculty_Task (
                Task_ID INT AUTO_INCREMENT PRIMARY KEY,
                Faculty_Project_ID INT NOT NULL,
                Assigned_To_Faculty_ID INT NOT NULL,
                Assigned_By_Faculty_ID INT NOT NULL,
                Task_Title VARCHAR(255) NOT NULL,
                Task_Description TEXT,
                Priority VARCHAR(20) DEFAULT 'Medium',
                Status VARCHAR(50) DEFAULT 'Pending',
                Due_Date DATE,
                Created_At TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                Updated_At DATETIME,
                FOREIGN KEY (Faculty_Project_ID) REFERENCES Faculty_Project(Faculty_Project_ID) ON DELETE CASCADE,
                FOREIGN KEY (Assigned_To_Faculty_ID) REFERENCES Faculty(Faculty_ID) ON DELETE CASCADE,
                FOREIGN KEY (Assigned_By_Faculty_ID) REFERENCES Faculty(Faculty_ID) ON DELETE CASCADE
            )
        """)

        # Universal automatic cleanup: Remove 'Member' roles for project leaders across all students
        cursor.execute("""
            DELETE tm 
            FROM Team_Member tm
            JOIN Project_Team pt ON tm.Team_ID = pt.Team_ID
            WHERE tm.Student_ID = pt.Leader_Student_ID 
              AND LOWER(tm.Role) = 'member'
        """)
        
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as err:
        print("MySQL Init Error:", err)


init_db()


@app.route('/')
def home():
    return jsonify({'status': 'success', 'message': 'Research Nexus Backend Active!'}), 200



# --- REGISTER API ---
@app.route('/api/register', methods=['POST'])
def register():
    data = request.json or {}
    role = data.get('role', 'student')
    email = data.get('email', '').strip().lower()
    password = data.get('password', '').strip()
    name = data.get('name', '').strip()
    phone = data.get('phone', '').strip()
    dept = data.get('department', '').strip()

    if not email or not password or not name:
        return jsonify({'status': 'error', 'message': 'Name, Email, Password required!'}), 400

    # Hash password before storing it in the database
    hashed_password = generate_password_hash(password)

    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        if role == 'student':
            roll_no = data.get('roll_number', '').strip()
            class_year = data.get('class_year', '').strip()

            cursor.execute(
                "SELECT Student_ID FROM Student WHERE LOWER(Email) = %s OR (Department = %s AND Class_Year = %s AND Roll_Number = %s)",
                (email, dept, class_year, roll_no)
            )

            if cursor.fetchone():
                return jsonify({'status': 'error', 'message': 'Student already exists!'}), 400

            cursor.execute(
                "INSERT INTO Student (Name, Email, Password, Phone, Roll_Number, Department, Class_Year) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (name, email, hashed_password, phone, roll_no, dept, class_year)
            )

        else:
            emp_id = data.get('employee_id', '').strip()

            cursor.execute(
                "SELECT Faculty_ID FROM Faculty WHERE LOWER(Email) = %s OR Employee_ID = %s",
                (email, emp_id)
            )

            if cursor.fetchone():
                return jsonify({'status': 'error', 'message': 'Faculty already exists!'}), 400

            cursor.execute(
                "INSERT INTO Faculty (Name, Email, Password, Phone, Employee_ID, Department) VALUES (%s, %s, %s, %s, %s, %s)",
                (name, email, hashed_password, phone, emp_id, dept)
            )

        conn.commit()

        return jsonify({'status': 'success', 'message': 'Registered successfully!'}), 201

    except Exception as e:
        if conn:
            conn.rollback()

        return jsonify({'status': 'error', 'message': str(e)}), 500

    finally:
        if cursor:
            cursor.close()

        if conn and conn.is_connected():
            conn.close()


# --- LOGIN API ---
@app.route('/api/login', methods=['POST'])
def login():
    data = request.json or {}
    role = data.get('role')
    email = data.get('email', '').strip().lower()
    password = data.get('password', '').strip()
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        table = 'Student' if role == 'student' else 'Faculty'
        cursor.execute(
            f"SELECT * FROM {table} WHERE LOWER(Email) = %s",
            (email,)
        )
        user = cursor.fetchone()
        # Verify entered password against stored password hash
        if user and check_password_hash(user['Password'], password):
            user.pop('Password', None)
            return jsonify({'status': 'success', 'user': user, 'role': role}), 200
        return jsonify({'status': 'error', 'message': 'Invalid Email or Password!'}), 401
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if conn and conn.is_connected():
            conn.close()


# --- SEARCH & DROPDOWNS ---
@app.route('/api/departments/list', methods=['GET'])
def get_departments():
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT Department FROM Student WHERE Department IS NOT NULL AND Department != ''")
        depts = [d[0] for d in cursor.fetchall()]
        return jsonify({'status': 'success', 'departments': depts}), 200
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


@app.route('/api/student/search-by-roll', methods=['POST'])
def search_student_by_roll():
    data = request.json or {}
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT Student_ID, Name, Email, PRN_No, Department, Roll_Number, Class_Year FROM Student WHERE Department = %s AND Roll_Number = %s",
            (data.get('department'), data.get('roll_number'))
        )
        student = cursor.fetchone()
        if student:
            return jsonify({'status': 'success', 'student': student}), 200
        return jsonify({'status': 'error', 'message': 'Student not found'}), 404
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


@app.route('/api/faculty/list', methods=['GET'])
def get_faculty_list():
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT Faculty_ID, Name, Department FROM Faculty")
        faculties = cursor.fetchall()
        return jsonify({'status': 'success', 'faculties': faculties}), 200
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


# --- STUDENT PROJECT & TEAM PROPOSAL ---

# 1. LEADER MODE WORKSPACE: Fetch project where logged in student is the LEADER
@app.route('/api/student/my-project/<int:student_id>', methods=['GET'])
def get_student_project(student_id):
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT 
                pt.Team_ID, 
                pt.Project_Title, 
                pt.Domain, 
                pt.Status, 
                pt.Leader_Student_ID,
                f.Name AS Supervisor_Name, 
                f.Department AS Supervisor_Dept
            FROM Project_Team pt
            LEFT JOIN Faculty f ON pt.Supervisor_Faculty_ID = f.Faculty_ID
            WHERE pt.Leader_Student_ID = %s
            ORDER BY pt.Team_ID DESC LIMIT 1
        """, (student_id,))

        project = cursor.fetchone()

        if project:
            cursor.execute("""
                SELECT s.Student_ID, s.Name, s.Roll_Number, s.Department, tm.Role 
                FROM Team_Member tm 
                JOIN Student s ON tm.Student_ID = s.Student_ID 
                WHERE tm.Team_ID = %s
            """, (project['Team_ID'],))

            members = cursor.fetchall()
            project['members'] = members
            
            additional_member_count = sum(1 for m in members if m['Role'].lower() != 'leader')
            project['additional_members_count'] = additional_member_count

            return jsonify({'status': 'success', 'has_team': True, 'project': project}), 200

        return jsonify({'status': 'success', 'has_team': False, 'message': 'No project led by this student.'}), 200

    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


# 2. TEAM MEMBER MODE WORKSPACE
@app.route('/api/student/joined-project/<int:student_id>', methods=['GET'])
def get_joined_project(student_id):
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT 
                pt.Team_ID, 
                pt.Project_Title, 
                pt.Domain, 
                pt.Status, 
                pt.Leader_Student_ID,
                f.Name AS Supervisor_Name, 
                f.Department AS Supervisor_Dept
            FROM Team_Member tm
            JOIN Project_Team pt ON tm.Team_ID = pt.Team_ID
            LEFT JOIN Faculty f ON pt.Supervisor_Faculty_ID = f.Faculty_ID
            WHERE tm.Student_ID = %s 
              AND LOWER(tm.Role) = 'member'
              AND pt.Leader_Student_ID != %s
            ORDER BY pt.Team_ID DESC LIMIT 1
        """, (student_id, student_id))

        project = cursor.fetchone()

        if project:
            cursor.execute("""
                SELECT s.Student_ID, s.Name, s.Roll_Number, s.Department, tm.Role 
                FROM Team_Member tm 
                JOIN Student s ON tm.Student_ID = s.Student_ID 
                WHERE tm.Team_ID = %s
            """, (project['Team_ID'],))

            project['members'] = cursor.fetchall()
            return jsonify({'status': 'success', 'has_team': True, 'project': project}), 200

        return jsonify({
            'status': 'success', 
            'has_team': False, 
            'message': 'No joined project found for this student as a member.'
        }), 200

    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()

        
@app.route('/api/team/create-proposal', methods=['POST'])
def create_team_proposal():
    conn = cursor = None
    try:
        data = request.json or {}
        title = data.get('title') or data.get('project_title')
        domain = data.get('domain', '')
        faculty_id = data.get('faculty_id') or data.get('supervisor_faculty_id')
        leader_id = data.get('leader_id') or data.get('leader_student_id')
        members = data.get('members', [])

        if not title or not faculty_id or not leader_id:
            return jsonify({
                'status': 'error',
                'message': 'Project Title, Supervisor, and Leader ID are required!'
            }), 400

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        insert_proposal_query = """
            INSERT INTO Project_Team (Project_Title, Domain, Supervisor_Faculty_ID, Leader_Student_ID, Status)
            VALUES (%s, %s, %s, %s, 'Pending')
        """
        cursor.execute(insert_proposal_query, (title, domain, faculty_id, leader_id))
        team_id = cursor.lastrowid

        try:
            cursor.execute("INSERT INTO Team_Member (Team_ID, Student_ID, Role) VALUES (%s, %s, 'Leader')", (team_id, leader_id))
        except Exception as leader_err:
            print("Leader Insert Warning:", leader_err)

        for m in members:
            student_id = None
            if isinstance(m, dict):
                student_id = m.get('Student_ID') or m.get('student_id') or m.get('id')
            elif isinstance(m, (int, str)):
                student_id = m

            if student_id and str(student_id) != str(leader_id):
                try:
                    cursor.execute("INSERT INTO Team_Member (Team_ID, Student_ID, Role) VALUES (%s, %s, 'Member')", (team_id, student_id))
                except Exception as m_err:
                    print(f"Member Insert Error for {student_id}:", m_err)

        try:
            notif_query = """
                INSERT INTO Dashboard_Notification (Recipient_User_ID, Recipient_Role, Title, Message)
                VALUES (%s, 'faculty', %s, %s)
            """
            notif_title = "New Proposal Received"
            notif_message = f"New team proposal '{title}' submitted for your approval."
            cursor.execute(notif_query, (faculty_id, notif_title, notif_message))
        except Exception as notif_err:
            print("Notification Warning:", str(notif_err))

        conn.commit()

        return jsonify({
            "status": "success",
            "message": "Team proposal submitted successfully!",
            "project_id": team_id
        }), 201

    except Exception as e:
        if conn: conn.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


# --- FACULTY DASHBOARD & PROPOSALS ---
@app.route('/api/faculty/overview-metrics/<int:faculty_id>', methods=['GET'])
def get_faculty_overview_metrics(faculty_id):
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT COUNT(*) AS total_projects FROM Project_Team WHERE Supervisor_Faculty_ID = %s AND Status = 'Approved'", (faculty_id,))
        total_projects = cursor.fetchone()['total_projects']
        
        cursor.execute("SELECT COUNT(*) AS pending_proposals FROM Project_Team WHERE Supervisor_Faculty_ID = %s AND Status = 'Pending'", (faculty_id,))
        pending_proposals = cursor.fetchone()['pending_proposals']
        
        cursor.execute("SELECT COUNT(*) AS pending_docs FROM Project_Document pd JOIN Project_Team pt ON pd.Project_ID = pt.Team_ID WHERE pt.Supervisor_Faculty_ID = %s AND pd.Status IN ('Pending', 'Under Review')", (faculty_id,))
        pending_docs_row = cursor.fetchone()
        pending_docs = pending_docs_row['pending_docs'] if pending_docs_row else 0
        
        return jsonify({
            'status': 'success',
            'metrics': {
                'total_projects': total_projects,
                'pending_proposals': pending_proposals,
                'pending_docs': pending_docs
            }
        }), 200
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


@app.route('/api/faculty/pending-proposals/<int:faculty_id>', methods=['GET'])
def get_pending_proposals(faculty_id):
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT pt.Team_ID as Project_ID, pt.Project_Title as Title, pt.Domain, 
                   pt.Leader_Student_ID as Leader_ID, pt.Status, s.Name as Leader_Name 
            FROM Project_Team pt 
            JOIN Student s ON pt.Leader_Student_ID = s.Student_ID 
            WHERE pt.Supervisor_Faculty_ID = %s 
            ORDER BY pt.Team_ID DESC
        """, (faculty_id,))
        proposals = cursor.fetchall()
        return jsonify({'status': 'success', 'proposals': proposals}), 200
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


@app.route('/api/faculty/update-proposal-status', methods=['POST'])
def update_proposal_status():
    data = request.json or {}
    team_id = data.get('project_id') or data.get('team_id')
    status = data.get('status')
    
    if not team_id or not status:
        return jsonify({'status': 'error', 'message': 'Missing team_id or status!'}), 400

    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("UPDATE Project_Team SET Status = %s WHERE Team_ID = %s", (status, team_id))
        
        try:
            cursor.execute("SELECT Leader_Student_ID, Project_Title FROM Project_Team WHERE Team_ID = %s", (team_id,))
            result = cursor.fetchone()
            if result:
                cursor.execute(
                    "INSERT INTO Dashboard_Notification (Recipient_User_ID, Recipient_Role, Title, Message) VALUES (%s, 'student', %s, %s)", 
                    (result['Leader_Student_ID'], f"Project Proposal {status}", f"Your project proposal '{result['Project_Title']}' has been {status.lower()}.")
                )
        except Exception as notif_err:
            print("Notification Warning:", str(notif_err))

        conn.commit()
        return jsonify({'status': 'success', 'message': f'Proposal successfully updated to {status}!'}), 200
    except Exception as e:
        if conn: conn.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


@app.route('/api/faculty/projects/<int:faculty_id>', methods=['GET'])
def get_faculty_projects(faculty_id):
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT pt.Team_ID, pt.Project_Title, pt.Domain, pt.Leader_Student_ID, s.Name AS Leader_Name, s.Department 
            FROM Project_Team pt 
            JOIN Student s ON pt.Leader_Student_ID = s.Student_ID 
            WHERE pt.Supervisor_Faculty_ID = %s AND pt.Status = 'Approved' 
            ORDER BY pt.Team_ID DESC
        """, (faculty_id,))
        projects = cursor.fetchall()
        
        for project in projects:
            cursor.execute("""
                SELECT s.Student_ID, s.Name, s.Roll_Number, tm.Role 
                FROM Team_Member tm 
                JOIN Student s ON tm.Student_ID = s.Student_ID 
                WHERE tm.Team_ID = %s
            """, (project['Team_ID'],))
            project['members'] = cursor.fetchall()
            
        return jsonify({'status': 'success', 'supervised_projects': projects}), 200
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


# --- FACULTY-TO-FACULTY COLLABORATION API ---

# 1. Register a Faculty Research/Collaboration Project (Faculty Leader)
@app.route('/api/faculty/project/create', methods=['POST'])
def create_faculty_project():
    data = request.json or {}
    title = data.get('title')
    domain = data.get('domain', '')
    description = data.get('description', '')
    leader_id = data.get('leader_faculty_id')
    members = data.get('members', [])  # List of Faculty IDs

    if not title or not leader_id:
        return jsonify({'status': 'error', 'message': 'Project title and Leader ID required!'}), 400

    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute(
            "INSERT INTO Faculty_Project (Project_Title, Domain, Description, Leader_Faculty_ID) VALUES (%s, %s, %s, %s)",
            (title, domain, description, leader_id)
        )
        project_id = cursor.lastrowid

        # Insert Leader as Member with Role 'Leader'
        cursor.execute(
            "INSERT INTO Faculty_Project_Member (Faculty_Project_ID, Faculty_ID, Role) VALUES (%s, %s, 'Leader')",
            (project_id, leader_id)
        )

        # Insert Co-Faculty Members
        for m_id in members:
            if str(m_id) != str(leader_id):
                cursor.execute(
                    "INSERT INTO Faculty_Project_Member (Faculty_Project_ID, Faculty_ID, Role) VALUES (%s, %s, 'Member')",
                    (project_id, m_id)
                )
                
                # Notify Co-Faculty
                cursor.execute(
                    "INSERT INTO Dashboard_Notification (Recipient_User_ID, Recipient_Role, Title, Message) VALUES (%s, 'faculty', %s, %s)",
                    (m_id, "Added to Faculty Project", f"You have been added as a co-investigator in '{title}'.")
                )

        conn.commit()
        return jsonify({'status': 'success', 'message': 'Faculty Research Project created successfully!', 'project_id': project_id}), 201

    except Exception as e:
        if conn: conn.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


# 2. Get All Faculty Research Projects (Led by faculty OR joined as co-investigator)
@app.route('/api/faculty/my-research-projects/<int:faculty_id>', methods=['GET'])
def get_faculty_research_projects(faculty_id):
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # Projects led by this faculty
        cursor.execute("""
            SELECT fp.*, f.Name AS Leader_Name 
            FROM Faculty_Project fp 
            JOIN Faculty f ON fp.Leader_Faculty_ID = f.Faculty_ID 
            WHERE fp.Leader_Faculty_ID = %s 
            ORDER BY fp.Faculty_Project_ID DESC
        """, (faculty_id,))
        led_projects = cursor.fetchall()

        for proj in led_projects:
            cursor.execute("""
                SELECT f.Faculty_ID, f.Name, f.Department, fpm.Role 
                FROM Faculty_Project_Member fpm 
                JOIN Faculty f ON fpm.Faculty_ID = f.Faculty_ID 
                WHERE fpm.Faculty_Project_ID = %s
            """, (proj['Faculty_Project_ID'],))
            proj['members'] = cursor.fetchall()

        # Projects joined as co-investigator/member
        cursor.execute("""
            SELECT fp.*, f.Name AS Leader_Name 
            FROM Faculty_Project_Member fpm
            JOIN Faculty_Project fp ON fpm.Faculty_Project_ID = fp.Faculty_Project_ID
            JOIN Faculty f ON fp.Leader_Faculty_ID = f.Faculty_ID
            WHERE fpm.Faculty_ID = %s AND LOWER(fpm.Role) = 'member'
            ORDER BY fp.Faculty_Project_ID DESC
        """, (faculty_id,))
        joined_projects = cursor.fetchall()

        for proj in joined_projects:
            cursor.execute("""
                SELECT f.Faculty_ID, f.Name, f.Department, fpm.Role 
                FROM Faculty_Project_Member fpm 
                JOIN Faculty f ON fpm.Faculty_ID = f.Faculty_ID 
                WHERE fpm.Faculty_Project_ID = %s
            """, (proj['Faculty_Project_ID'],))
            proj['members'] = cursor.fetchall()

        return jsonify({
            'status': 'success',
            'led_projects': led_projects,
            'joined_projects': joined_projects
        }), 200

    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


# 3. Assign Task to Co-Faculty Member
@app.route('/api/faculty/task/assign', methods=['POST'])
def assign_faculty_task():
    data = request.json or {}
    project_id = data.get('project_id')
    assigned_to = data.get('assigned_to_faculty_id')
    assigned_by = data.get('assigned_by_faculty_id')
    title = data.get('title')
    desc = data.get('description', '')
    priority = data.get('priority', 'Medium')
    due_date = data.get('due_date')

    if not project_id or not assigned_to or not title:
        return jsonify({'status': 'error', 'message': 'Project ID, assigned member, and task title required!'}), 400

    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO Faculty_Task (Faculty_Project_ID, Assigned_To_Faculty_ID, Assigned_By_Faculty_ID, Task_Title, Task_Description, Priority, Due_Date)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (project_id, assigned_to, assigned_by, title, desc, priority, due_date))

        cursor.execute("""
            INSERT INTO Dashboard_Notification (Recipient_User_ID, Recipient_Role, Title, Message)
            VALUES (%s, 'faculty', 'New Research Task Assigned', %s)
        """, (assigned_to, f"You have been assigned a new task: '{title}'."))

        conn.commit()
        return jsonify({'status': 'success', 'message': 'Task assigned successfully!'}), 201

    except Exception as e:
        if conn: conn.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


# 4. Get Tasks for a Faculty Project
@app.route('/api/faculty/project-tasks/<int:project_id>', methods=['GET'])
def get_faculty_project_tasks(project_id):
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT ft.*, f.Name AS Assigned_To_Name 
            FROM Faculty_Task ft 
            JOIN Faculty f ON ft.Assigned_To_Faculty_ID = f.Faculty_ID 
            WHERE ft.Faculty_Project_ID = %s 
            ORDER BY ft.Due_Date ASC
        """, (project_id,))

        tasks = cursor.fetchall()
        return jsonify({'status': 'success', 'tasks': tasks}), 200

    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


# 5. Update Faculty Task Status
@app.route('/api/faculty/task/update-status', methods=['POST'])
def update_faculty_task_status():
    data = request.json or {}
    task_id = data.get('task_id')
    status = data.get('status')

    if not task_id or not status:
        return jsonify({'status': 'error', 'message': 'Task ID and status required!'}), 400

    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("UPDATE Faculty_Task SET Status = %s, Updated_At = NOW() WHERE Task_ID = %s", (status, task_id))
        conn.commit()
        return jsonify({'status': 'success', 'message': 'Task status updated successfully!'}), 200

    except Exception as e:
        if conn: conn.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


# --- TASKS API (FOR TEAM MEMBERS & WORKSPACE) ---
@app.route('/api/student/tasks/<int:student_id>', methods=['GET'])
def get_student_tasks(student_id):
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        
        cursor.execute("""
            SELECT pt.*, p.Project_Title 
            FROM Project_Task pt
            JOIN Project_Team p ON pt.Project_ID = p.Team_ID
            WHERE pt.Assigned_To_Student_ID = %s
            ORDER BY pt.Due_Date ASC
        """, (student_id,))
        tasks = cursor.fetchall()
        
        active_count = sum(1 for t in tasks if t['Status'] in ['Pending', 'In Progress'])
        return jsonify({
            'status': 'success',
            'tasks': tasks,
            'active_count': active_count
        }), 200
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


@app.route('/api/student/task/update-status', methods=['POST'])
def update_task_status():
    data = request.json or {}
    task_id = data.get('task_id')
    status = data.get('status')
    
    if not task_id or not status:
        return jsonify({'status': 'error', 'message': 'Task ID and status are required!'}), 400

    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE Project_Task 
            SET Status = %s, Updated_At = NOW() 
            WHERE Task_ID = %s
        """, (status, task_id))
        conn.commit()
        
        return jsonify({'status': 'success', 'message': 'Task status updated successfully!'}), 200
    except Exception as e:
        if conn: conn.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


# --- DOCUMENTS & NOTIFICATIONS ---
@app.route('/api/document/upload', methods=['POST'])
def upload_document():
    if 'file' not in request.files: 
        return jsonify({'status': 'error', 'message': 'No file uploaded!'}), 400
    
    file = request.files['file']
    project_id = request.form.get('project_id') or request.form.get('team_id')
    student_id = request.form.get('student_id')
    doc_type = request.form.get('doc_type', 'Report')
    student_message = request.form.get('student_message') or request.form.get('message') or ''
    
    if not file or not allowed_file(file.filename): 
        return jsonify({'status': 'error', 'message': 'Invalid file type!'}), 400
    if not project_id or not student_id: 
        return jsonify({'status': 'error', 'message': 'Missing IDs!'}), 400

    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        
        cursor.execute("SELECT Team_ID, Project_Title, Supervisor_Faculty_ID FROM Project_Team WHERE Team_ID = %s", (int(project_id),))
        proj = cursor.fetchone()
        
        if not proj:
            cursor.execute("""
                SELECT pt.Team_ID, pt.Project_Title, pt.Supervisor_Faculty_ID 
                FROM Project_Team pt 
                LEFT JOIN Team_Member tm ON pt.Team_ID = tm.Team_ID 
                WHERE pt.Leader_Student_ID = %s OR tm.Student_ID = %s LIMIT 1
            """, (int(student_id), int(student_id)))
            proj = cursor.fetchone()
            
        if not proj: 
            return jsonify({'status': 'error', 'message': 'No project found!'}), 404

        filename = secure_filename(file.filename)
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(file_path)

        cursor.execute(
            "INSERT INTO Project_Document (Project_ID, Uploaded_By_Student_ID, File_Name, File_Path, Doc_Type, Student_Message) VALUES (%s, %s, %s, %s, %s, %s)", 
            (proj['Team_ID'], int(student_id), filename, file_path, doc_type, student_message)
        )
        
        if proj.get('Supervisor_Faculty_ID'):
            try: 
                msg_text = f"New {doc_type} submitted for '{proj.get('Project_Title', '')}'."
                if student_message.strip():
                    msg_text += f" Note: {student_message.strip()}"

                cursor.execute(
                    "INSERT INTO Dashboard_Notification (Recipient_User_ID, Recipient_Role, Title, Message, Is_Read) VALUES (%s, 'faculty', 'New Document Submission', %s, FALSE)", 
                    (proj['Supervisor_Faculty_ID'], msg_text)
                )
            except Exception as notify_err: 
                print("Notif Insert Error:", str(notify_err))

        conn.commit()
        return jsonify({'status': 'success', 'message': 'Document uploaded successfully!'}), 201

    except Exception as e:
        if conn: conn.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


@app.route('/api/faculty/project-documents/<int:project_id>', methods=['GET'])
@app.route('/api/document/project/<int:project_id>', methods=['GET'])
def get_project_documents(project_id):
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT pd.*, s.Name AS Student_Name 
            FROM Project_Document pd 
            JOIN Student s ON pd.Uploaded_By_Student_ID = s.Student_ID 
            WHERE pd.Project_ID = %s 
            ORDER BY pd.Uploaded_At DESC
        """, (project_id,))
        return jsonify({'status': 'success', 'documents': cursor.fetchall()}), 200
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


@app.route('/api/document/view/<path:filename>', methods=['GET'])
def view_document(filename):
    try:
        return send_from_directory(app.config['UPLOAD_FOLDER'], filename, as_attachment=False)
    except Exception as e:
        return jsonify({'status': 'error', 'message': f'File not found: {str(e)}'}), 404


@app.route('/api/faculty/review-document', methods=['POST'])
@app.route('/api/document/review', methods=['POST'])
def review_document():
    data = request.json or {}
    doc_id = data.get('document_id') or data.get('doc_id')
    status = data.get('status', 'Changes Requested')
    feedback = data.get('feedback', '')
    
    if not doc_id:
        return jsonify({'status': 'error', 'message': 'Missing document_id!'}), 400

    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("UPDATE Project_Document SET Faculty_Feedback = %s, Status = %s, Reviewed_At = NOW() WHERE Document_ID = %s", (feedback, status, doc_id))
        
        try:
            cursor.execute("SELECT Uploaded_By_Student_ID, File_Name FROM Project_Document WHERE Document_ID = %s", (doc_id,))
            doc = cursor.fetchone()
            if doc:
                cursor.execute(
                    "INSERT INTO Dashboard_Notification (Recipient_User_ID, Recipient_Role, Title, Message) VALUES (%s, 'student', %s, %s)", 
                    (doc['Uploaded_By_Student_ID'], f"Document Status: {status}", f"Your file '{doc['File_Name']}' was reviewed. Feedback: {feedback}")
                )
        except Exception as notif_err:
            print("Notification Warning:", str(notif_err))

        conn.commit()
        return jsonify({'status': 'success', 'message': 'Review saved successfully!'}), 200
    except Exception as e: 
        if conn: conn.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


@app.route('/api/notifications/<role>/<int:user_id>', methods=['GET'])
def get_notifications(role, user_id):
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT Notification_ID as id, Title as title, Message as message FROM Dashboard_Notification WHERE Recipient_User_ID = %s AND Recipient_Role = %s AND (Is_Read IS NULL OR Is_Read = FALSE OR Is_Read = 0) ORDER BY Notification_ID ASC",
            (user_id, role)
        )
        notifications = cursor.fetchall()

        if notifications:
            notif_ids = [n['id'] for n in notifications if 'id' in n and n['id']]
            if notif_ids:
                format_strings = ','.join(['%s'] * len(notif_ids))
                cursor.execute(f"UPDATE Dashboard_Notification SET Is_Read = TRUE WHERE Notification_ID IN ({format_strings})", tuple(notif_ids))
                conn.commit()

        return jsonify({'status': 'success', 'notifications': notifications}), 200
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


@app.route('/api/notifications/mark-read/<int:notification_id>', methods=['POST'])
def mark_notification_read(notification_id):
    conn = cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE Dashboard_Notification SET Is_Read = 1 WHERE Notification_ID = %s", (notification_id,))
        conn.commit()
        return jsonify({'status': 'success', 'message': 'Notification marked as read'}), 200
    except Exception as e:
        if conn: conn.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()


if __name__ == '__main__':
    app.run(debug=True, port=5000)