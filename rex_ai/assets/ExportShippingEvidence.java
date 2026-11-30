// Export read-only observations for REX-AI's bundled fixtures.
// @category REX-AI

import java.nio.file.Files;
import java.nio.file.Path;

import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.util.headless.HeadlessScript;
import ghidra.framework.Application;
import ghidra.program.model.listing.Function;

public class ExportShippingEvidence extends HeadlessScript {
    @Override
    public void run() throws Exception {
        if (analysisTimeoutOccurred()) {
            throw new IllegalStateException("Ghidra analysis timed out");
        }
        Path output = Path.of(getScriptArgs()[0]);
        DecompInterface decompiler = new DecompInterface();
        try {
            if (!decompiler.openProgram(currentProgram)) {
                throw new IllegalStateException(decompiler.getLastMessage());
            }
            if (getScriptArgs().length == 2 && getScriptArgs()[1].equals("benchmark")) {
                for (Function function : currentProgram.getFunctionManager().getFunctions(true)) {
                    String name = function.getName().replaceFirst("^_", "");
                    if (name.matches("bench_(shipping|booking|membership|printing)_(inline|helper|limited)_(fee|threshold)")) {
                        export(decompiler, output, name, function);
                    }
                }
            } else {
                exportFunction(decompiler, output, "shipping_fee_cents");
                exportFunction(decompiler, output, "free_shipping_min_cents");
            }
            Files.writeString(output.resolve("pe-metadata.txt"),
                currentProgram.getLanguage().getProcessor() + "\n"
                + currentProgram.getDefaultPointerSize() * 8 + "\n"
                + Long.toUnsignedString(currentProgram.getImageBase().getOffset(), 16) + "\n");
            Files.writeString(output.resolve("provider-version.txt"), Application.getApplicationVersion());
        } finally {
            decompiler.dispose();
        }
    }

    private void exportFunction(DecompInterface decompiler, Path output, String name) throws Exception {
        for (Function function : currentProgram.getFunctionManager().getFunctions(true)) {
            if (!function.getName().equals(name) && !function.getName().equals("_" + name)) {
                continue;
            }
            export(decompiler, output, name, function);
            return;
        }
        throw new IllegalStateException("Expected fixture function is missing: " + name);
    }

    private void export(DecompInterface decompiler, Path output, String name, Function function) throws Exception {
        DecompileResults result = decompiler.decompileFunction(function, 15, monitor);
        if (!result.decompileCompleted() || result.getDecompiledFunction() == null) {
            throw new IllegalStateException("Cannot decompile " + name + ": " + result.getErrorMessage());
        }
        Files.writeString(output.resolve(name + ".txt"),
            function.getEntryPoint() + "\n" + result.getDecompiledFunction().getC());
    }
}
