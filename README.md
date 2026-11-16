# Marketplace Secondhand Online (Azure)

## Despre
Aplicatia propusa este un magazin online in care utilizatorii pot atat sa vanda produse proprii cat si sa cumpere alte produse postate de catre alti utilizatori. 

## Roluri: 
- Vizitator = utilizator neautentificat, poate doar sa vizioneze anunturile publice 
- Utilizator = autentificat, poate publica, edita si urmari anunturi in functie de permisiunile acestuia + poate vedea datele de contact ale vanzatorului pentru a il putea contacta
- Admin = moderator, sterge anunturile raportate sau inchide conturile utilizatorilor cu multiple rapoarte

## Functionalitati: 

1. Operatii CRUD pentru anunturile vanzarii obiectelor (creare, stergere, editare, citire). Fiecare anunt avand: titlu, descriere, pret, categorie, multiple poze (cel mai probabil prima fiind principala) si un utilizator asociat care a postat anuntul.
2. Lista de anunturi (sortata descrescator dupa data postarii) cu filtrare dupa categorie si interval de pret. 
3. Thumbnail-uri bazate pe pozele adaugate de catre publicantul anuntului.
4. Marcarea categoriilor si a anunturilor ca favorite
5. Primirea unei notificari pentru anunturi dintr-o categorie/ lista favorita.
6. O pagina de home cu anunturile favorite ale unui utilizator.
7. Operatiile de moderare ale adminului (ascunderea anuturilor, categoriilor etc.)
8. Moderare automata folosind Azure AI = cand un anunt este publicat, acesta urmeaza sa fie scanat si, in cazul in care primeste un flag, sa fie adaugat intr-o lista de verificare a adminului.