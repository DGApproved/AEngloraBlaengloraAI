package modular;

/* App.java — Generator surface. [App] is available when all four A.I. routes
 * are inactive and Calculator is not occupying the multifunction display slot.
 * Terminal is an included module but remains an optional load dependency. */
import system.MatrixState;
import java.io.*;
import java.lang.reflect.*;

public class App {
    private final MatrixState state;
    public App(MatrixState s){state=s;}

    public void launch(){
        if(state.isCalculatorEnabled){status("SYS_APP: CALCULATOR_OCCUPIES_VISUAL_SLOT");return;}
        state.setCapabilityActive("APP",true);
        state.setForegroundFocus(MatrixState.FOCUS_APP);
        File f=find();
        if(f==null){status("SYS_APP: GENERATOR_NOT_FOUND");return;}
        launchGenerator(f);
    }

    public boolean isRunning(){return callBool("hasRunningSlot",new Class<?>[]{String.class},"APP");}
    public boolean isFocused(){return callBool("isManagedSlotFocused",new Class<?>[]{MatrixState.class,String.class},state,"APP");}
    public void focus(){callVoid("focusSlot",new Class<?>[]{MatrixState.class,String.class},state,"APP");state.setForegroundFocus(MatrixState.FOCUS_APP);}
    public void stop(){callVoid("stopManagedSlot",new Class<?>[]{MatrixState.class,String.class},state,"APP");state.setCapabilityActive("APP",false);}

    private void launchGenerator(File f){
        try{
            Class<?> cls=Class.forName("modular.Terminal");
            Method mm=cls.getMethod("startExternalSlot",MatrixState.class,String.class,File.class,String[].class);
            mm.invoke(null,state,"APP",f,new String[0]);
            focus();
        }catch(ClassNotFoundException e){
            status("SYS_APP: TERMINAL_MODULE_UNAVAILABLE");
        }catch(Exception e){
            status("SYS_APP: "+rootMessage(e));
        }
    }

    private boolean callBool(String method,Class<?>[] types,Object...args){
        try{
            Class<?> cls=Class.forName("modular.Terminal");
            Object out=cls.getMethod(method,types).invoke(null,args);
            return Boolean.TRUE.equals(out);
        }catch(Exception ignored){return false;}
    }
    private void callVoid(String method,Class<?>[] types,Object...args){
        try{
            Class<?> cls=Class.forName("modular.Terminal");
            cls.getMethod(method,types).invoke(null,args);
        }catch(Exception e){status("SYS_APP: TERMINAL_MODULE_UNAVAILABLE");}
    }
    private String rootMessage(Exception e){
        Throwable t=e;
        while(t.getCause()!=null)t=t.getCause();
        return t.getMessage()==null?t.getClass().getSimpleName():t.getMessage();
    }
    private File find(){
        String root=System.getenv("AITECH_ROOT");
        if(root!=null){File f=new File(root,"session.noq/dgapi/src/Generator.sh");if(f.isFile())return f;}
        if(state.aiHomeDirectory!=null){
            for(String n:new String[]{"session.noq/dgapi/src/Generator.sh","AItech/session.noq/dgapi/src/Generator.sh"}){
                File f=new File(state.aiHomeDirectory,n);if(f.isFile())return f;
            }
        }
        return null;
    }
    private void status(String x){
        if(state.statusLabel!=null)state.statusLabel.setText(x);
        if(state.chatHistory!=null)state.chatHistory.appendSystem(x);
    }
}
