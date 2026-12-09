/** Optional, per-tab recovery metadata; never session cookies, CSRF tokens or internal credentials. */
export const tabStore={
 get(key:string){try{return sessionStorage.getItem(key);}catch{return null;}},
 set(key:string,value:string){try{sessionStorage.setItem(key,value);}catch{/* In-memory recovery still works. */}},
 remove(key:string){try{sessionStorage.removeItem(key);}catch{/* Storage can be disabled by the browser. */}},
};
