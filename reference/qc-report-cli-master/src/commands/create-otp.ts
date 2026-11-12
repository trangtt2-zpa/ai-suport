import { readQcCredentials } from "../shared/env";
import { createOtp } from "../shared/otp";

const { otpSecret } = readQcCredentials();
console.log(createOtp(otpSecret));
