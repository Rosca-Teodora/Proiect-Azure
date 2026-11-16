# Smart Task Manager in Azure

## Despre: 
Proiectul propus este un Task Manager bazat pe aplicatia populara de gestiune a proiectelor, Jira. Aceasta este o aplicatie care ajuta la structurarea task-urilor astfel incat sa poata fi implementate diferite workflow-uri (precum Agile sau Kanban). 



### Functionalitati: 
- Operatii CRUD pentru: proiecte (denumite board-uri), coloane (care pot fi numite, de exemplu: "To do", "Done", "Bugs" etc.), task-uri (tichetele propriu-zise ce trebuie rezolvate de catre membrii proiectului), comentarii (individuale per task)
- Autentificare cu Microsoft Entra ID
- Asignarea task-urilor catre membrii board-ului facuta de owner/ admin si autoasignarea facuta de membrii simpli 
- Gestionarea membrilor board-ului de catre owner
- Crearea unui draft de task ce poate fi aprobat de utilizator folosind un LLM (genereaza titlu, descriere, prioritate dintr-o descriere scurta)
- Atasamente pentru task-uri (fisiere sau screenshot-uri depinzand de caz) pastrate in Blob Storage
- Notificari in cazul asignarii unui membru catre un task sau in cazul primirii unui comentariu

### Tech Stack: 
- Django REST framework backend API 
- React + TypeScript frontend 

### Roluri utilizatori: 
- Membru al unui board (proiect)
- Owner/ Admin board  

### Arhitectura propusa: 

![alt text](arhitectura.png)

### Servicii Azure
- **Compute:** App Service (API-ul, ca container Docker), Static Web Apps (frontend), Azure Function (notificari)
- **Storage:** Azure Database for PostgreSQL, Blob Storage (atasamente)
- **Networking:** VNet cu subnet-uri si NSG, private endpoints pentru baza de date, Blob, Key Vault si Azure OpenAI
- **Security:** Entra ID, Managed Identity (fara parole in cod), RBAC, Key Vault pentru secrete
- **Integrare:** Service Bus pentru notificari asincrone (retry, dead-letter queue)
- **Observabilitate:** Application Insights, Log Analytics cu interogari KQL, alerte
- **Deployment:** Terraform pentru infrastructura, Docker + Azure Container Registry, CI/CD cu GitHub Actions
