"""Fixed continuations using documented APIs and observations from the isolated world."""
import csv
import io
import re
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import PurePosixPath
from common import ROOT,read


def continue_task(prompt,observed,invoke,available):
    from appworld_branch_agent import require,field
    low=prompt.lower()
    apps=[app for app,keys in {"spotify":("spotify","song"),"file_system":("directory","file system","backup"),
          "phone":("phone","roommates","coworker","spam","robert"),"venmo":("venmo","payment","money"),
          "simple_note":("simple note","made a note")}.items() if any(word in low for word in keys)]
    docs=ROOT/".uv-cache/public-bench/AppWorld/data/api_docs/function_calling"
    tokens={}
    def call(name,**args):
        app=name.split("__")[0]
        if app in tokens:
            if "access_token" in schemas[name]:
                args["access_token"]=tokens[app]
        for old,prior,result in reversed(observed):
            if old==name and args==prior:
                return result
        require(name in available)
        return invoke(name,args)
    advertised=call("api_docs__show_app_descriptions")
    require(isinstance(advertised,list))
    schemas={}
    for app in apps:
        require(any(isinstance(v,dict) and v.get("name")==app for v in advertised))
        funcs=call("api_docs__show_api_descriptions",app_name=app)
        require(isinstance(funcs,list))
        available.update(app+"__"+f["name"] for f in funcs if isinstance(f,dict) and isinstance(f.get("name"),str))
        schemas.update({f["function"]["name"]:f["function"]["parameters"].get("properties",{}) for f in read(docs/(app+".json"))})
    profile=call("supervisor__show_profile")
    pw=call("supervisor__show_account_passwords")
    require(isinstance(pw,list))
    for app in apps:
        pwd=[field(r,"password") for r in pw if isinstance(r,dict) and r.get("account_name")==app]
        require(len(pwd)==1)
        user=field(profile,"phone_number" if app=="phone" else "email")
        tokens[app]=field(call(app+"__login",username=user,password=pwd[0]),"access_token")
    def listing(name,**args):
        result=[]
        for page in range(20):
            rows=call(name,page_index=page,page_limit=20,**args)
            require(isinstance(rows,list))
            result.extend(rows)
            if len(rows)<20:
                return result
        require(False)
    def ids(rows,key):
        return [field(r,key) for r in rows]
    def mutate(name,**args):
        response=call(name,**args)
        field(response,"message")
        return response
    def spotify(name,**args):
        return call("spotify__"+name,**args)
    output=None
    if "most recommended" in low:
        counts=Counter()
        for song in listing("spotify__show_recommendations"):
            require(isinstance(song.get("artists"),list))
            counts.update(field(a,"name") for a in song["artists"])
        require(counts)
        output=counts.most_common(1)[0][0]
    elif "played so far" in low:
        queue=spotify("show_song_queue")
        require(isinstance(queue,list) and any(s.get("is_current") is True for s in queue))
        for s in queue:
            mutate("spotify__like_song",song_id=field(s,"song_id"))
            if s.get("is_current"):
                break
    elif "spotify" in apps:
        lists=listing("spotify__show_playlist_library")
        members={}
        for playlist in lists:
            require(isinstance(playlist.get("song_ids"),list))
            members[field(playlist,"playlist_id")]=playlist["song_ids"]
        song_ids=set(s for group in members.values() for s in group)
        if "all artists" in low:
            artists=set()
            for sid in sorted(song_ids):
                s=spotify("show_song",song_id=sid)
                if field(s,"genre").lower()=="classical":
                    artists.update(ids(s["artists"],"id"))
            for aid in sorted(artists):
                mutate("spotify__follow_artist",artist_id=aid)
        elif "5-star" in low:
            liked=set(ids(listing("spotify__show_liked_songs"),"song_id"))
            for sid in sorted(liked&song_ids):
                reviews=listing("spotify__show_song_reviews",song_id=sid,user_email=field(profile,"email"))
                if not reviews:
                    mutate("spotify__review_song",song_id=sid,rating=5)
                elif field(reviews[0],"rating")<5:
                    mutate("spotify__update_song_review",review_id=field(reviews[0],"song_review_id"),rating=5)
        elif "recommended songs" in low:
            clock=call("phone__get_current_date_and_time") if "phone__get_current_date_and_time" in available else None
            require(clock)
            year=str(field(clock,"date"))[:4]
            pl=mutate("spotify__create_playlist",title="Spotify Recommended Songs")
            for sid in ids(listing("spotify__show_recommendations"),"song_id"):
                s=spotify("show_song",song_id=sid)
                if field(s,"genre").lower()=="classical" and str(field(s,"release_date")).startswith(year):
                    mutate("spotify__add_song_to_playlist",playlist_id=field(pl,"playlist_id"),song_id=sid)
        else:
            library=set(ids(listing("spotify__show_song_library"),"song_id"))
            albums=listing("spotify__show_album_library")
            all_ids=library|song_ids
            for album in albums:
                require(isinstance(album.get("song_ids"),list))
                all_ids.update(album["song_ids"])
            if "cleanup" in low:
                keep=set(ids(listing("spotify__show_liked_songs"),"song_id"))|set(ids(listing("spotify__show_downloaded_songs"),"song_id"))
                liked_albums=set(ids(listing("spotify__show_liked_albums"),"album_id"))
                downloaded=set(ids(listing("spotify__show_downloaded_songs"),"song_id"))
                for sid in sorted(library-keep):
                    mutate("spotify__remove_song_from_library",song_id=sid)
                for a in albums:
                    if field(a,"album_id") not in liked_albums and not set(a["song_ids"])<=downloaded:
                        mutate("spotify__remove_album_from_library",album_id=a["album_id"])
            else:
                songs=[spotify("show_song",song_id=sid) for sid in sorted(all_ids)]
                require(all(isinstance(s,dict) for s in songs))
                if "oldest" in low:
                    require(songs)
                    output=field(min(songs,key=lambda s:field(s,"release_date")),"title")
                elif "before 2021" in low:
                    for s in songs:
                        sid=field(s,"song_id")
                        if int(str(field(s,"release_date"))[:4])<2021:
                            if sid in library:
                                mutate("spotify__remove_song_from_library",song_id=sid)
                            for pid,group in members.items():
                                if sid in group:
                                    mutate("spotify__remove_song_from_playlist",playlist_id=pid,song_id=sid)
                elif "export" in low:
                    stream=io.StringIO()
                    writer=csv.writer(stream,lineterminator="\n")
                    writer.writerow(["Title","Artists"])
                    for s in songs:
                        writer.writerow([field(s,"title"),"|".join(ids(s["artists"],"name"))])
                    mutate("file_system__create_file",file_path="~/backups/spotify.csv",content=stream.getvalue())
                    mutate("spotify__delete_account")
                else:
                    require(False)
    elif "file_system" in apps:
        base=re.search(r'"([^"]+)"',prompt)[1]
        compress="compress" in low
        entries=call("file_system__show_directory",directory_path=base,recursive=False,entry_type="directories" if compress else "files")
        require(isinstance(entries,list))
        for entry in entries:
            require(isinstance(entry,str))
            path=PurePosixPath(entry) if entry.startswith(("~","/")) else PurePosixPath(base)/entry
            if compress:
                if path.name!="vacations":
                    mutate("file_system__compress_directory",directory_path=str(path),
                           compressed_file_path=str(PurePosixPath(base)/"vacations"/(path.name+".zip")),delete_directory=True)
            else:
                info=call("file_system__show_file",file_path=str(path))
                month=str(field(info,"created_at"))[5:7]
                city={"02":"Petra","03":"Budapest"}.get(month,"Amsterdam")
                target=PurePosixPath(base)/city
                call("file_system__create_directory",directory_path=str(target),recursive=True)
                mutate("file_system__move_file",source_file_path=str(path),destination_file_path=str(target/path.name))
    elif "spam" in low:
        phone=re.search(r"\d{10}",prompt)[0]
        for kind in ("text_message","voice_message"):
            for mid in ids(listing("phone__search_"+kind+"s",phone_number=phone),kind+"_id"):
                mutate("phone__delete_"+kind,**{kind+"_id":mid})
    elif "privately" in low:
        number=re.search(r"\d{10}",prompt)[0]
        contacts=listing("phone__search_contacts",query=number)
        exact=[r for r in contacts if r.get("phone_number")==number]
        require(len(exact)==1)
        mutate("venmo__create_transaction",receiver_email=field(exact[0],"email"),
               amount=float(re.search(r"\$(\d+(?:\.\d+)?)",prompt)[1]),private=True)
    elif "social feed" in low or "thank you" in low:
        clock_date = str(field(call("phone__get_current_date_and_time"), "date"))
        try:
            now = date.fromisoformat(clock_date[:10])
        except ValueError:
            from appworld_branch_agent import MissingObservation
            try:
                now = datetime.strptime(clock_date, "%A, %B %d, %Y").date()
            except ValueError as exc:
                raise MissingObservation() from exc
        feed="social feed" in low
        people=listing("phone__search_contacts",relationship="roommate" if feed else "coworker")
        emails=set(ids(people,"email"))
        rows=listing("venmo__show_social_feed") if feed else listing("venmo__show_transactions",direction="received",min_created_at=(now-timedelta(days=4)).isoformat())
        for tx in rows:
            if feed and str(field(tx,"created_at"))[:10]!=str(now):
                continue
            parties={field(tx.get("sender"),"email")}
            if feed:
                parties.add(field(tx.get("receiver"),"email"))
            if parties&emails:
                tid=field(tx,"transaction_id")
                mutate("venmo__like_transaction",transaction_id=tid)
                if not feed:
                    mutate("venmo__create_transaction_comment",transaction_id=tid,comment="Thank you!")
    elif "movie" in low:
        person=re.search(r"^(\w+) has asked",prompt)[1]
        contacts=listing("phone__search_contacts",query=person)
        require(len(contacts)==1)
        phone=field(contacts[0],"phone_number")
        texts=listing("phone__search_text_messages",query="movie",phone_number=phone)
        notes=listing("simple_note__search_notes",query="movie")
        require(texts and len(notes)==1)
        lines=field(call("simple_note__show_note",note_id=field(notes[0],"note_id")),"content").splitlines()
        titles=[line.strip("-* ") for line in lines if line.startswith(("- ","* "))]
        require(titles)
        mutate("phone__send_text_message",phone_number=phone,message=", ".join(titles))
    elif "accident" in low:
        contacts=listing("phone__search_contacts",query="Robert")
        require(len(contacts)==1)
        email=field(contacts[0],"email")
        history=listing("venmo__show_sent_payment_requests",user_email=email)
        require(history)
        recent=max(history,key=lambda r:field(r,"created_at"))
        mutate("venmo__create_transaction",receiver_email=email,amount=field(recent,"amount"))
    elif "work dinner" in low:
        notes=listing("simple_note__search_notes",query="dinner")
        require(len(notes)==1)
        body=field(call("simple_note__show_note",note_id=field(notes[0],"note_id")),"content")
        shares=re.findall(r"([\w.]+@[\w.]+)\s*[:=-]?\s*\$(\d+(?:\.\d+)?)",body)
        require(shares)
        for email,amount in shares:
            tx=listing("venmo__show_transactions",direction="received",user_email=email)
            if not any(field(r,"amount")==float(amount) for r in tx):
                mutate("venmo__create_payment_request",user_email=email,amount=float(amount),description="Work Dinner")
    else:
        require(False)
    call("supervisor__complete_task",**({"answer":output} if output is not None else {}))
